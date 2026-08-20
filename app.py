import datetime as dt
import os
from functools import wraps

import pandas as pd
from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for)

from config import Config
from services import reporting
from services.importer import import_file
from services.store import Store

app = Flask(__name__)
app.config.from_object(Config)

store = Store(app.config["SQLALCHEMY_DATABASE_URI"],
              seed_dir=app.config["SEED_DIR"])


# ------------------------------------------------------------------ yardimci

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user"):
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def ctx():
    return reporting.build_context(store)


@app.template_filter("num")
def fmt_num(v, digits=1):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    text = ("{:,.%df}" % digits).format(float(v))
    return text.replace(",", "\u00a0").replace(".", ",").replace("\u00a0", ".")


@app.context_processor
def inject_globals():
    return {"now": dt.datetime.now, "app_name": "SahaMetrik"}


def squad_filter(index_like):
    """?takim= parametresine gore oyuncu kumesi dondurur."""
    squad = request.args.get("takim", "hepsi")
    players = ctx()["players"]
    if squad in ("U15", "U16"):
        ids = players[players["squad"] == squad].index
    else:
        squad = "hepsi"
        ids = players.index
    return squad, ids


# --------------------------------------------------------------------- auth

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        u = request.form.get("username", "").strip()
        p = request.form.get("password", "")
        if (u == app.config["ADMIN_USER"] and p == app.config["ADMIN_PASS"]):
            session["user"] = u
            return redirect(request.args.get("next") or url_for("dashboard"))
        error = "Kullanıcı adı veya parola hatalı."
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/health")
def health():
    return {"status": "ok", "data_version": store.version()}


# ----------------------------------------------------------------- sayfalar

@app.route("/")
@login_required
def dashboard():
    c = ctx()
    squad, ids = squad_filter(c["players"].index)
    scores = c["scores"][c["scores"].index.isin(ids)]
    gps = c["gps"][c["gps"]["player_id"].isin(ids) & ~c["gps"]["combined"]]

    kpi = {
        "players": int(len(ids)),
        "sessions": len([s for s in c["sessions"]
                         if squad == "hepsi" or s["squad"] == squad]),
        "minutes": round(float(gps["duration_min"].sum())),
        "distance_km": round(float(gps["total_distance_m"].sum()) / 1000, 1),
    }

    # Gunluk takim yuku (grafik)
    daily = (gps[gps["session_date"].notna()]
             .groupby(gps["session_date"].dt.date)
             .agg(distance=("total_distance_m", "sum"),
                  hsr=("hsr_m", "sum"),
                  minutes=("duration_min", "sum")))
    load_chart = {
        "labels": [d.strftime("%d.%m") for d in daily.index],
        "distance": [round(v / 1000, 2) for v in daily["distance"]],
        "hsr": [round(v, 0) for v in daily["hsr"]],
    }

    top = (scores.sort_values("genel", ascending=False).head(6)
           .join(c["players"][["full_name", "squad"]]))
    top_rows = [{"player_id": int(i), "name": r["full_name"],
                 "squad": r["squad"], "genel": r["genel"],
                 "profile": c["profiles"].get(i, "—")}
                for i, r in top.iterrows()]

    prof_counts = (c["profiles"][c["profiles"].index.isin(ids)]
                   .value_counts().to_dict())
    consistent = sum(1 for v in c["validation"] if v["consistent"])

    return render_template(
        "dashboard.html", squad=squad, kpi=kpi, load_chart=load_chart,
        top_rows=top_rows, prof_counts=prof_counts,
        validation=c["validation"], consistent=consistent,
        sessions=[s for s in c["sessions"]
                  if squad == "hepsi" or s["squad"] == squad][:5])


@app.route("/oyuncular")
@login_required
def players_page():
    c = ctx()
    squad, ids = squad_filter(None)
    rows = []
    for pid in ids:
        p = c["players"].loc[pid]
        s = c["scores"].loc[pid] if pid in c["scores"].index else None
        rows.append({
            "player_id": int(pid), "name": p["full_name"], "squad": p["squad"],
            "height": p["height_cm"], "weight": p["weight_kg"],
            "genel": None if s is None else s["genel"],
            "dims": None if s is None else {d: s[d] for d in c["dimensions"]},
            "profile": c["profiles"].get(pid, "—"),
            "minutes": (c["features"].loc[pid, "minutes_total"]
                        if pid in c["features"].index else 0),
        })
    rows.sort(key=lambda r: (r["genel"] is None, -(r["genel"] or 0)))
    return render_template("players.html", rows=rows, squad=squad,
                           dimensions=c["dimensions"])


@app.route("/oyuncu/<int:player_id>")
@login_required
def player_detail(player_id):
    c = ctx()
    if player_id not in c["players"].index:
        abort(404)
    card = reporting.player_card(c, player_id)
    fvp = c["fvp"]
    fvp_rows = (fvp[fvp["player_id"] == player_id]
                .groupby("week")
                .agg(pmax=("pmax", "max"), v0=("v0", "max"),
                     f0=("f0", "max"), sfv=("sfv", "mean"),
                     max_speed=("max_speed_kmh", "max"))
                .round(1).reset_index().to_dict("records"))
    return render_template("player_detail.html", card=card,
                           dimensions=c["dimensions"], fvp_rows=fvp_rows)


@app.route("/oturumlar")
@login_required
def sessions_page():
    c = ctx()
    squad, _ = squad_filter(None)
    sessions = [s for s in c["sessions"]
                if squad == "hepsi" or s["squad"] == squad]
    return render_template("sessions.html", sessions=sessions, squad=squad)


@app.route("/oturum/<date>/<fmt>")
@login_required
def session_detail(date, fmt):
    c = ctx()
    try:
        day = dt.date.fromisoformat(date)
    except ValueError:
        abort(404)
    gps = c["gps"]
    sub = gps[(gps["session_date"].dt.date == day) & (gps["fmt"] == fmt)
              & ~gps["combined"]]
    if sub.empty:
        abort(404)
    squad = sub["squad"].iloc[0]

    drills = []
    for (set_no, game_no, title), d in sub.groupby(
            ["set_no", "game_no", "drill_title"], dropna=False):
        drills.append({
            "label": title if isinstance(title, str) and title.strip()
            else "Set {} · Oyun {}".format(
                int(set_no) if pd.notna(set_no) else "?",
                int(game_no) if pd.notna(game_no) else "?"),
            "set_no": set_no, "game_no": game_no,
            "players": int(d["player_id"].nunique()),
            "minutes": round(float(d["duration_min"].mean()), 1),
            "dist_per_min": round(float(d["total_distance_m"].sum()
                                        / d["duration_min"].sum()), 1),
        })
    drills.sort(key=lambda x: (x["set_no"] if pd.notna(x["set_no"]) else 99,
                               x["game_no"] if pd.notna(x["game_no"]) else 99))

    g = sub.groupby("player_id")
    table = pd.DataFrame({
        "minutes": g["duration_min"].sum(),
        "distance": g["total_distance_m"].sum(),
        "dist_per_min": g["total_distance_m"].sum() / g["duration_min"].sum(),
        "hsr": g["hsr_m"].sum(),
        "max_speed": g["max_speed_kmh"].max(),
        "acc": g["acc_count"].sum(),
        "dec": g["dec_count"].sum(),
        "dsl": g["dsl"].sum(),
    }).join(c["players"][["full_name"]])
    table = table.sort_values("dist_per_min", ascending=False)
    rows = [dict(player_id=int(i), **r) for i, r in
            table.round(1).iterrows()]

    chart = {
        "labels": [r["full_name"] for r in rows],
        "dist_per_min": [r["dist_per_min"] for r in rows],
        "hsr": [r["hsr"] for r in rows],
    }
    return render_template("session_detail.html", date=day, fmt=fmt,
                           squad=squad, drills=drills, rows=rows, chart=chart)


@app.route("/testler")
@login_required
def tests_page():
    c = ctx()
    squad, ids = squad_filter(None)
    td = c["tests_detail"]
    if len(td):
        td = td[td["player_id"].isin(ids)]
    kinds = [k for k in c["test_labels"] if len(td) and (td["test_kind"] == k).any()]

    tables = {}
    for kind in kinds:
        sub = td[td["test_kind"] == kind]
        rows = {}
        for _, r in sub.iterrows():
            week = int(r["week"]) if pd.notna(r["week"]) else 0
            rows.setdefault(r["player_id"], {})[week] = r["metrics"].get("primary")
        weeks = sorted({w for d in rows.values() for w in d})
        out = []
        for pid, d in rows.items():
            name = c["players"].loc[pid, "full_name"]
            vals = {w: d.get(w) for w in weeks}
            delta = None
            if len(weeks) >= 2 and vals[weeks[0]] and vals[weeks[-1]]:
                delta = (vals[weeks[-1]] - vals[weeks[0]]) / abs(vals[weeks[0]]) * 100
                if kind in c["lower_is_better"]:
                    delta = -delta
                delta = round(delta, 1)
            out.append({"player_id": int(pid), "name": name,
                        "vals": vals, "delta": delta})
        out.sort(key=lambda r: r["name"])
        tables[kind] = {"label": c["test_labels"][kind], "weeks": weeks,
                        "rows": out,
                        "unit": "sn" if kind in c["lower_is_better"]
                        else ("W" if kind == "rast" else "m")}
    return render_template("tests.html", tables=tables, squad=squad)


@app.route("/model")
@login_required
def model_page():
    c = ctx()
    scatter = []
    for pid in c["scores"].index:
        scatter.append({
            "x": float(c["scores"].loc[pid, "dayaniklilik"]),
            "y": float(c["scores"].loc[pid, "patlayicilik"]),
            "name": c["players"].loc[pid, "full_name"],
            "profile": c["profiles"].get(pid, "—"),
        })
    return render_template(
        "model.html", loadings=c["loadings"], dimensions=c["dimensions"],
        centers=c["cluster_centers"], validation=c["validation"],
        scatter=scatter,
        n_players=len(c["scores"]),
        n_drills=int((~c["gps"]["combined"]).sum()))


@app.route("/veri-yukleme", methods=["GET", "POST"])
@login_required
def upload_page():
    reports = []
    if request.method == "POST":
        kind = request.form.get("kind", "gps")
        squad = request.form.get("squad", "U15")
        fmt = request.form.get("fmt") or None
        date = request.form.get("session_date") or None
        week = request.form.get("week") or None
        files = [f for f in request.files.getlist("files") if f and f.filename]
        if not files:
            flash("Dosya seçilmedi.", "error")
        for f in files:
            try:
                rep = import_file(store, f, kind, squad, fmt=fmt,
                                  session_date=date,
                                  week=int(week) if week else None)
                reports.append(rep.as_dict())
            except Exception as exc:  # kullaniciya anlasilir hata
                reports.append({"filename": f.filename, "kind": kind,
                                "inserted": 0, "new_players": [],
                                "warnings": ["İçe aktarılamadı: {}".format(exc)]})
        if reports:
            flash("{} dosya işlendi.".format(len(reports)), "ok")
    return render_template("upload.html", reports=reports)


@app.route("/rapor/<int:player_id>")
@login_required
def report_page(player_id):
    c = ctx()
    if player_id not in c["players"].index:
        abort(404)
    card = reporting.player_card(c, player_id)
    return render_template("report.html", card=card,
                           dimensions=c["dimensions"])


@app.errorhandler(404)
def not_found(_):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)),
            debug=True)
