"""Réplication Kafka à trois brokers : un broker tué pendant l'envoi, sur un topic à 3 copies et un topic à 1 copie (C1.4).

Lancer depuis la racine du dépôt : python data/validation/kafka-replication/validate.py
Prérequis : Docker Desktop. Python standard uniquement côté hôte.
Le cluster de la preuve (compose.yml de ce dossier) est créé puis supprimé par le run : le Kafka de la plateforme
n'est pas touché.
"""
import json
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"

COMPOSE = ["docker", "compose", "-f", "docker-compose.yml", "-f", "data/validation/kafka-replication/compose.yml"]
NODES = {1: "market-kafka-r1", 2: "market-kafka-r2", 3: "market-kafka-r3"}
SERVICES = ["kafka-r1", "kafka-r2", "kafka-r3"]
VOLUMES = [f"{name}-data" for name in NODES.values()]
BOOTSTRAP = ",".join(f"{service}:9092" for service in SERVICES)
WATCHER = "market-replication-veille"
RF3, RF1 = "preuve-rf3", "preuve-rf1"
# Répartition imposée : chaque broker dirige une partition de chaque topic, la panne en touche toujours une sur trois.
TOPICS = {RF3: ["--replica-assignment", "1:2:3,2:3:1,3:1:2", "--config", "min.insync.replicas=2"],
          RF1: ["--replica-assignment", "1,2,3"]}
SENDERS = {RF3: "market-replication-sonde-rf3", RF1: "market-replication-sonde-rf1"}
PARTITIONS, TOUCHED = 3, 0
RATE, BEFORE, OUTAGE, AFTER = 50, 20, 60, 30
# Cible d'équipe : écritures rétablies en moins de 30 s. C'est aussi le délai d'abandon du producteur : au-delà,
# une écriture en attente devient une erreur.
TARGET = 30

STEPS = []


def run(key, cmd, check=True):
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    (RUN / f"{len(STEPS) + 1:02d}-{key}.log").write_text(
        f"Commande : {' '.join(cmd)}\nCode : {p.returncode}\nSTDOUT :\n{p.stdout}\nSTDERR :\n{p.stderr}", encoding="utf-8")
    STEPS.append({"etape": key, "code": p.returncode})
    print(f"{key} : code {p.returncode}", flush=True)
    if check and p.returncode != 0:
        raise SystemExit(f"{key} en échec, voir {RUN}")
    return p.stdout


def quiet(cmd):
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def kafka_cli(node, tool, *args):
    return ["docker", "exec", NODES[node], f"/opt/kafka/bin/{tool}", "--bootstrap-server", "localhost:9092", *args]


def probe(*args, name=None):
    mode = ["-d", "--name", name] if name else ["--rm"]
    return COMPOSE + ["run", *mode, "--no-deps", "-v", "./data/validation/kafka-replication:/validation",
                      "--entrypoint", "python", "spark-orders", "/validation/probe.py", *map(str, args)]


def lines(name):
    return [json.loads(line) for line in quiet(["docker", "logs", name]).splitlines() if line.startswith("{")]


def docker_time(name, field):
    value = quiet(["docker", "inspect", "-f", f"{{{{.State.{field}}}}}", name]).strip()
    return datetime.fromisoformat(value[:26].rstrip("Z") + "+00:00").timestamp()


def wait_for(what, done, timeout):
    deadline = time.monotonic() + timeout
    while not done():
        if time.monotonic() > deadline:
            raise SystemExit(f"{what} : toujours pas après {timeout} s, voir {RUN}")
        time.sleep(1)


def states():
    return [s for s in lines(WATCHER) if "topics" in s]


def in_sync(state, size):
    return all(len(p["isr"]) == size for p in state["topics"][RF3].values())


def pct(values, q):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(q * len(values)))], 2) if values else None


def longest_silence(times):
    times = sorted(times)
    return round(max((b - a for a, b in zip(times, times[1:])), default=0.0), 2)


def analyse(topic, killed, restarted):
    issues = [a for a in lines(SENDERS[topic]) if "seq" in a]
    acked = [a for a in issues if not a["error"]]
    failed = [a for a in issues if a["error"]]
    back = json.loads(run(f"relecture-{topic}", probe("read", BOOTSTRAP, topic)).strip().splitlines()[-1])
    found = {int(seq): n for seq, n in back["numeros"].items()}
    # Un message envoyé juste avant l'arrêt et acquitté après la bascule a subi la panne : il compte « pendant ».
    periods = {"avant": lambda a: a["done"] < killed, "pendant": lambda a: a["done"] >= killed and a["sent"] < restarted,
               "apres": lambda a: a["sent"] >= restarted}
    delays = {name: [a["done"] - a["sent"] for a in acked if inside(a)] for name, inside in periods.items()}
    errors = {}
    for a in failed:
        errors[a["error"]] = errors.get(a["error"], 0) + 1
    return {
        "envoyes": RATE * (BEFORE + OUTAGE + AFTER), "issues": len(issues), "acquittes": len(acked), "erreurs": len(failed),
        "erreurs_par_code": errors,
        "erreurs_par_partition": {str(p): sum(1 for a in failed if a["partition"] == p) for p in range(PARTITIONS)},
        "silence_par_partition_s": {str(p): longest_silence(a["done"] for a in acked if a["partition"] == p)
                                    for p in range(PARTITIONS)},
        "silence_du_topic_s": longest_silence(a["done"] for a in acked),
        "delai_acquittement_s": {name: {"p50": pct(d, 0.5), "p99": pct(d, 0.99), "max": pct(d, 1)}
                                 for name, d in delays.items()},
        "relus": back["lus"], "relus_attendus": back["attendus"],
        "acquittes_absents": sum(1 for a in acked if a["seq"] not in found),
        "numeros_en_double": sum(1 for n in found.values() if n > 1),
        "erreurs_retrouvees_dans_le_topic": sum(1 for a in failed if a["seq"] in found),
    }


def one_broker_lost():
    run("veille", probe("watch", BOOTSTRAP, f"{RF3},{RF1}", 0.5, name=WATCHER))
    wait_for("état des topics", lambda: states() and in_sync(states()[-1], 3), 60)
    for topic, name in SENDERS.items():
        run(f"sonde-{topic}", probe("send", BOOTSTRAP, topic, PARTITIONS, RATE, BEFORE + OUTAGE + AFTER, TARGET, name=name))
    wait_for("premiers acquittements", lambda: all(lines(name) for name in SENDERS.values()), 60)

    time.sleep(BEFORE)
    before = states()[-1]
    victim = before["topics"][RF3][str(TOUCHED)]["leader"]
    run("arret-brutal", ["docker", "kill", NODES[victim]])
    quiet(["docker", "wait", NODES[victim]])
    killed = docker_time(NODES[victim], "FinishedAt")
    time.sleep(OUTAGE)
    during = states()[-1]
    run("relance", ["docker", "start", NODES[victim]])
    restarted = docker_time(NODES[victim], "StartedAt")

    for name in SENDERS.values():
        quiet(["docker", "wait", name])
    wait_for("retour à trois réplicas synchronisés", lambda: in_sync(states()[-1], 3), 180)
    watched = states()
    (RUN / "etat-topics.jsonl").write_text("\n".join(json.dumps(s) for s in lines(WATCHER)) + "\n", encoding="utf-8")
    for topic, name in SENDERS.items():
        (RUN / f"acquittements-{topic}.jsonl").write_text(
            "\n".join(json.dumps(a) for a in lines(name)) + "\n", encoding="utf-8")

    def first(done, since):
        return next((round(s["t"] - since, 1) for s in watched if s["t"] > since and done(s)), None)

    return {
        "broker_arrete": victim, "arret_utc": datetime.fromtimestamp(killed, timezone.utc).isoformat(),
        "panne_s": round(restarted - killed, 1),
        "etat": {"avant": before["topics"], "pendant": during["topics"], "apres": watched[-1]["topics"]},
        "isr_reduit_s": first(lambda s: all(victim not in p["isr"] for p in s["topics"][RF3].values()), killed),
        "nouveau_chef_s": first(lambda s: s["topics"][RF3][str(TOUCHED)]["leader"] not in (victim, -1), killed),
        "resynchronisation_s": first(lambda s: in_sync(s, 3), restarted),
        RF3: analyse(RF3, killed, restarted), RF1: analyse(RF1, killed, restarted),
    }


def cleanup():
    quiet(["docker", "rm", "-f", WATCHER, *SENDERS.values()])
    quiet(COMPOSE + ["rm", "-sfv", *SERVICES])
    quiet(["docker", "volume", "rm", *VOLUMES])


def main():
    RUN.mkdir(parents=True)
    cleanup()
    try:
        run("build", COMPOSE + ["build", "spark-orders"])
        run("cluster", COMPOSE + ["up", "-d", "--wait", *SERVICES])
        for topic, options in TOPICS.items():
            run(f"topic-{topic}", kafka_cli(1, "kafka-topics.sh", "--create", "--topic", topic, *options))
        quorum = run("quorum", kafka_cli(1, "kafka-metadata-quorum.sh", "describe", "--status"))
        controller = int(re.search(r"LeaderId:\s+(\d+)", quorum)[1])
        a = one_broker_lost()
        run("topics-fin", kafka_cli(1, "kafka-topics.sh", "--describe"))
    finally:
        for node, name in NODES.items():
            (RUN / f"broker-{node}.log").write_text(quiet(["docker", "logs", name]), encoding="utf-8")
        cleanup()

    victim, rf3, rf1 = a["broker_arrete"], a[RF3], a[RF1]
    during = a["etat"]["pendant"]
    worst = max(rf3["silence_par_partition_s"].values())
    checks = [
        ("3 copies : aucune erreur d'envoi", rf3["erreurs"] == 0 and rf3["acquittes"] == rf3["envoyes"]),
        ("3 copies : tout message acquitté est dans le topic, une seule fois",
         rf3["acquittes_absents"] == 0 and rf3["numeros_en_double"] == 0 and rf3["relus"] == rf3["acquittes"]),
        ("3 copies : pendant la panne, deux réplicas synchronisés par partition, sans le broker arrêté",
         all(len(p["isr"]) == 2 and victim not in p["isr"] for p in during[RF3].values())),
        ("3 copies : un autre broker dirige la partition touchée",
         during[RF3][str(TOUCHED)]["leader"] not in (victim, -1)),
        ("3 copies : trois réplicas synchronisés après la relance", a["resynchronisation_s"] is not None),
        (f"3 copies : écritures rétablies en moins de {TARGET} s sur chaque partition", worst < TARGET),
        ("1 copie, même panne : des envois en erreur, tous sur la partition du broker arrêté",
         rf1["erreurs"] > 0 and rf1["erreurs"] == rf1["erreurs_par_partition"][str(TOUCHED)]),
        ("1 copie : la partition touchée reste muette toute la panne",
         rf1["silence_par_partition_s"][str(TOUCHED)] >= OUTAGE),
        ("1 copie : aucun message acquitté perdu, le disque du broker ayant survécu",
         rf1["acquittes_absents"] == 0 and rf1["numeros_en_double"] == 0),
    ]
    results = {
        "execution_utc": STAMP,
        "parametres": {"brokers": 3, "partitions": PARTITIONS, "debit_par_s": RATE, "avant_s": BEFORE, "panne_s": OUTAGE,
                       "apres_s": AFTER, "cible_s": TARGET, "abandon_producteur_s": TARGET,
                       "topics": {RF3: "3 copies, min.insync.replicas=2", RF1: "1 copie"}},
        "controleur_actif_au_depart": controller,
        "broker_arrete_etait_controleur": controller == victim,
        "un_broker_perdu": a,
        "verifications": [{"verification": name, "ok": bool(ok)} for name, ok in checks],
        "statut": "OK" if all(ok for _, ok in checks) else "ECHEC",
        "etapes": STEPS,
    }
    (RUN / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    write_report(results)
    print(f"réplication Kafka : {results['statut']} ({RUN.name})")


def describe(state):
    return ", ".join(f"p{p} chef {v['leader'] if v['leader'] != -1 else 'aucun'} ISR {v['isr']}" for p, v in sorted(state.items()))


def write_report(r):
    p, a = r["parametres"], r["un_broker_perdu"]
    rf3, rf1 = a[RF3], a[RF1]

    def row(label, value):
        return f"| {label} | {value(rf3)} | {value(rf1)} |"

    def delay(period):
        return lambda t: "{p50} / {p99} / {max}".format(**t["delai_acquittement_s"][period])

    lines_ = [
        "# Réplication Kafka à trois brokers — un broker perdu pendant l'envoi (C1.4)",
        "",
        f"Exécution UTC : {r['execution_utc']}. Statut : **{r['statut']}**.",
        "",
        f"Scénario : trois brokers Kafka 3.9 en KRaft, chacun broker et contrôleur. Deux topics de {p['partitions']} "
        f"partitions, dont chaque broker dirige une partition : `{RF3}` ({p['topics'][RF3]}) et `{RF1}` "
        f"({p['topics'][RF1]}, le réglage du compose de démonstration). Un producteur par topic, `acks=all` et "
        f"idempotence comme `produce_orders.py`, envoie {p['debit_par_s']} messages numérotés par seconde et abandonne "
        f"un message après {p['abandon_producteur_s']} s. Après {p['avant_s']} s, le broker {a['broker_arrete']} est tué "
        f"(`docker kill`, sans arrêt propre), reste arrêté {a['panne_s']} s, puis est relancé sur son disque.",
        "",
        f"Contrôleur actif au départ : broker {r['controleur_actif_au_depart']}"
        + (" (le broker arrêté : la panne comprend l'élection d'un nouveau contrôleur)."
           if r["broker_arrete_etait_controleur"] else " (pas le broker arrêté)."),
        "",
        "Référence : chaque topic est relu en entier après la panne, et chaque numéro acquitté doit s'y trouver une fois.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c['verification']} | {'OK' if c['ok'] else 'ÉCHEC'} |" for c in r["verifications"]],
        "",
        "| Mesure | 3 copies | 1 copie |",
        "|---|---|---|",
        row("Messages envoyés", lambda t: t["envoyes"]),
        row("Acquittés", lambda t: t["acquittes"]),
        row("En erreur", lambda t: f"{t['erreurs']} {t['erreurs_par_code'] or ''}".strip()),
        row("Erreurs par partition (0, 1, 2)", lambda t: " / ".join(map(str, t["erreurs_par_partition"].values()))),
        row("Plus long silence par partition (s)", lambda t: " / ".join(map(str, t["silence_par_partition_s"].values()))),
        row("Plus long silence du topic (s)", lambda t: t["silence_du_topic_s"]),
        row("Délai d'acquittement avant la panne, p50 / p99 / max (s)", delay("avant")),
        row("Délai d'acquittement pendant la panne (s)", delay("pendant")),
        row("Délai d'acquittement après la relance (s)", delay("apres")),
        row("Messages relus dans le topic", lambda t: f"{t['relus']} sur {t['relus_attendus']}"),
        row("Acquittés absents du topic", lambda t: t["acquittes_absents"]),
        row("Numéros en double", lambda t: t["numeros_en_double"]),
        row("Messages en erreur retrouvés dans le topic", lambda t: t["erreurs_retrouvees_dans_le_topic"]),
        "",
        "Le silence d'une partition est le plus long intervalle entre deux acquittements : c'est la durée pendant "
        "laquelle le producteur n'a rien pu y écrire. Un message est rangé « pendant la panne » s'il a été envoyé "
        "avant la relance et que son issue est arrivée après l'arrêt. Avant la panne, le p99 comprend la première "
        "seconde d'envoi, où le producteur ouvre ses connexions.",
        "",
        "À 3 copies, les trois partitions se taisent, pas seulement celle que dirigeait le broker arrêté : avec "
        "`acks=all`, les deux autres chefs attendent ce broker tant qu'il compte parmi les réplicas synchronisés. Le "
        "contrôleur ne le déclare perdu qu'après 9 s sans signe de vie (`broker.session.timeout.ms`, valeur par "
        "défaut) : c'est ce délai qui fait la durée de la bascule. À 1 copie, les messages en erreur sont ceux que le "
        f"producteur a abandonnés après {p['abandon_producteur_s']} s ; ceux envoyés ensuite ont attendu la relance.",
        "",
        "| Bascule du topic à 3 copies | Valeur |",
        "|---|---|",
        f"| Broker arrêté sorti des réplicas synchronisés | {a['isr_reduit_s']} s après l'arrêt |",
        f"| Nouveau chef pour la partition {TOUCHED} | {a['nouveau_chef_s']} s après l'arrêt |",
        f"| Retour à trois réplicas synchronisés | {a['resynchronisation_s']} s après la relance |",
        "",
        "| État des partitions | 3 copies | 1 copie |",
        "|---|---|---|",
        *[f"| {label} | {describe(a['etat'][key][RF3])} | {describe(a['etat'][key][RF1])} |"
          for label, key in (("Avant l'arrêt", "avant"), ("Pendant la panne", "pendant"), ("Après la relance", "apres"))],
        "",
        "L'état des partitions est relevé toutes les 0,5 s auprès d'un broker joignable : les délais de bascule sont "
        "lus à cette précision.",
        "",
        "Fichiers : `acquittements-<topic>.jsonl` (une ligne par message : envoi, issue, erreur), `etat-topics.jsonl` "
        "(chef et réplicas synchronisés de chaque partition), `broker-<n>.log`, un `.log` par commande lancée, "
        "`results.json`.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines_) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
