"""Réplication Kafka à trois brokers : un broker tué pendant l'envoi, puis deux sur trois (C1.4).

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
# Un broker perdu : 3 copies contre 1. Deux brokers perdus : trois producteurs sur trois topics à 3 copies.
RF3, RF1 = "preuve-rf3", "preuve-rf1"
ALL, QUIT, ONE = "preuve-acks-all", "preuve-acks-all-abandon", "preuve-acks-1"
# Répartition imposée : chaque broker dirige une partition de chaque topic, la panne en touche toujours une sur trois.
THREE_COPIES = ["--replica-assignment", "1:2:3,2:3:1,3:1:2", "--config", "min.insync.replicas=2"]
TOPICS = {RF3: THREE_COPIES, RF1: ["--replica-assignment", "1,2,3"], ALL: THREE_COPIES, QUIT: THREE_COPIES,
          ONE: THREE_COPIES}
SENDERS = {topic: f"market-replication-sonde-{topic.removeprefix('preuve-')}" for topic in TOPICS}
PARTITIONS, RATE = 3, 50
BEFORE, OUTAGE, AFTER = 20, 60, 30
# Cible d'équipe : écritures rétablies en moins de 30 s. C'est aussi le délai d'abandon du producteur : au-delà,
# une écriture en attente devient une erreur.
TARGET = 30
# Deux brokers perdus : il reste le broker 1. Un producteur patient, qui attend plus longtemps que la panne comme
# produce_orders.py (300 s par défaut), et deux qui abandonnent pendant la panne.
LOST, LOST_BEFORE, LOST_OUTAGE, LOST_AFTER = (2, 3), 10, 30, 30
PATIENT, GIVE_UP = 120, 15
# Un acquittement déjà en route au moment de l'arrêt arrive dans les millisecondes qui suivent.
MARGIN = 1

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


def kafka_cli(tool, *args):
    return ["docker", "exec", NODES[1], f"/opt/kafka/bin/{tool}", "--bootstrap-server", "localhost:9092", *args]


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


def in_sync(partitions):
    return all(len(p["isr"]) == 3 for p in partitions.values())


def pct(values, q):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(q * len(values)))], 2) if values else None


def longest_silence(times):
    times = sorted(times)
    return round(max((b - a for a, b in zip(times, times[1:])), default=0.0), 2)


def per_partition(value):
    return {str(p): value(p) for p in range(PARTITIONS)}


def outage(senders, victims, seconds, before, down):
    # senders : topic -> (délai d'abandon du producteur, acks). Le premier topic sert à suivre les réplicas.
    topics = list(senders)
    # Topics créés juste avant leur panne : chaque broker dirige alors sa partition, même après une bascule précédente.
    for topic in topics:
        run(f"topic-{topic}", kafka_cli("kafka-topics.sh", "--create", "--topic", topic, *TOPICS[topic]))
    wait_for("état des topics", lambda: states() and all(topic in states()[-1]["topics"] for topic in topics), 60)
    for topic, (give_up, acks) in senders.items():
        run(f"sonde-{topic}", probe("send", BOOTSTRAP, topic, PARTITIONS, RATE, seconds, give_up, acks, name=SENDERS[topic]))
    wait_for("premiers acquittements", lambda: all(lines(SENDERS[topic]) for topic in topics), 60)
    started = time.monotonic()
    victims = victims or [int(re.search(r"LeaderId:\s+(\d+)",
                                        run("quorum", kafka_cli("kafka-metadata-quorum.sh", "describe", "--status")))[1])]
    names = [NODES[v] for v in victims]
    time.sleep(max(0.0, before - (time.monotonic() - started)))
    state = {"avant": states()[-1]["topics"]}
    run("arret-brutal", ["docker", "kill", *names])
    quiet(["docker", "wait", *names])
    killed = max(docker_time(name, "FinishedAt") for name in names)
    time.sleep(down)
    state["pendant"] = states()[-1]["topics"]
    run("relance", ["docker", "start", *names])
    restarted = min(docker_time(name, "StartedAt") for name in names)

    quiet(["docker", "wait", *(SENDERS[topic] for topic in topics)])
    wait_for("retour à trois réplicas synchronisés", lambda: in_sync(states()[-1]["topics"][topics[0]]), 180)
    watched = states()
    state["apres"] = watched[-1]["topics"]
    for topic in topics:
        (RUN / f"acquittements-{topic}.jsonl").write_text(
            "\n".join(json.dumps(a) for a in lines(SENDERS[topic])) + "\n", encoding="utf-8")

    # Tant que la majorité des contrôleurs manque, le broker restant annonce encore trois réplicas : la
    # resynchronisation se lit après le dernier relevé où il en manquait un.
    short = [s["t"] for s in watched if s["t"] > killed and not in_sync(s["topics"][topics[0]])]
    return {
        "brokers_arretes": victims, "arret_utc": datetime.fromtimestamp(killed, timezone.utc).isoformat(),
        "panne_s": round(restarted - killed, 1),
        "etat": {when: {topic: found[topic] for topic in topics} for when, found in state.items()},
        "replica_retire_s": round(short[0] - killed, 1) if short else None,
        "resynchronisation_s": next((round(s["t"] - restarted, 1) for s in watched if short and s["t"] > short[-1]), None),
        **{topic: analyse(topic, seconds, killed, restarted) for topic in topics},
    }, watched, killed


def analyse(topic, seconds, killed, restarted):
    issues = [a for a in lines(SENDERS[topic]) if "seq" in a]
    acked = [a for a in issues if not a["error"]]
    failed = [a for a in issues if a["error"]]
    back = json.loads(run(f"relecture-{topic}", probe("read", BOOTSTRAP, topic)).strip().splitlines()[-1])
    found = {int(seq): n for seq, n in back["numeros"].items()}
    # Un message envoyé juste avant l'arrêt et acquitté après la bascule a subi la panne : il compte « pendant ».
    periods = {"avant": lambda a: a["done"] < killed, "pendant": lambda a: a["done"] >= killed and a["sent"] < restarted,
               "apres": lambda a: a["sent"] >= restarted}
    delays = {name: [a["done"] - a["sent"] for a in acked if inside(a)] for name, inside in periods.items()}
    alone = [a for a in acked if killed + MARGIN <= a["done"] < restarted]
    resumed = per_partition(lambda p: min((a["done"] for a in acked if a["partition"] == p and a["done"] >= restarted),
                                          default=None))
    errors = {}
    for a in failed:
        errors[a["error"]] = errors.get(a["error"], 0) + 1
    return {
        "envoyes": RATE * seconds, "issues": len(issues), "acquittes": len(acked), "erreurs": len(failed),
        "erreurs_par_code": errors,
        "erreurs_par_partition": per_partition(lambda p: sum(1 for a in failed if a["partition"] == p)),
        "silence_par_partition_s": per_partition(lambda p: longest_silence(a["done"] for a in acked if a["partition"] == p)),
        "silence_du_topic_s": longest_silence(a["done"] for a in acked),
        "delai_acquittement_s": {name: {"p50": pct(d, 0.5), "p99": pct(d, 0.99), "max": pct(d, 1)}
                                 for name, d in delays.items()},
        "acquittes_entre_arret_et_relance": len(alone),
        "acquittes_entre_arret_et_relance_par_partition": per_partition(lambda p: sum(1 for a in alone if a["partition"] == p)),
        "ecritures_retablies_s": (round(max(resumed.values()) - restarted, 2) if all(resumed.values()) else None),
        "relus": back["lus"], "relus_attendus": back["attendus"], "numeros_relus": len(found),
        "acquittes_absents": sum(1 for a in acked if a["seq"] not in found),
        "acquittes_en_double": sum(1 for a in acked if found.get(a["seq"], 0) > 1),
        "erreurs_retrouvees_dans_le_topic": sum(1 for a in failed if a["seq"] in found),
        "erreurs_en_double": sum(1 for a in failed if found.get(a["seq"], 0) > 1),
        "copies_max": max(found.values(), default=0),
    }


def one_broker_lost():
    # Le broker tué est le contrôleur actif : le pire cas d'une panne simple, élection du contrôleur comprise.
    a, watched, killed = outage({RF3: (TARGET, "all"), RF1: (TARGET, "all")}, None, BEFORE + OUTAGE + AFTER, BEFORE, OUTAGE)
    victim = a["brokers_arretes"][0]
    touched = next(p for p, v in a["etat"]["avant"][RF3].items() if v["leader"] == victim)
    a["partition_touchee"] = touched
    a["nouveau_chef_s"] = next((round(s["t"] - killed, 1) for s in watched
                                if s["t"] > killed and s["topics"][RF3][touched]["leader"] not in (victim, -1)), None)
    rf3, rf1, during = a[RF3], a[RF1], a["etat"]["pendant"]
    return a, [
        ("Un broker perdu, 3 copies : aucune erreur d'envoi", rf3["erreurs"] == 0 and rf3["acquittes"] == rf3["envoyes"]),
        ("Un broker perdu, 3 copies : chaque message est dans le topic, une seule fois",
         rf3["acquittes_absents"] == 0 and rf3["copies_max"] == 1 and rf3["relus"] == rf3["envoyes"]),
        ("Un broker perdu, 3 copies : pendant la panne, deux réplicas synchronisés par partition, sans le broker arrêté",
         all(len(p["isr"]) == 2 and victim not in p["isr"] for p in during[RF3].values())),
        ("Un broker perdu, 3 copies : un autre broker dirige la partition touchée",
         during[RF3][touched]["leader"] not in (victim, -1)),
        ("Un broker perdu, 3 copies : trois réplicas synchronisés après la relance", in_sync(a["etat"]["apres"][RF3])),
        (f"Un broker perdu, 3 copies : écritures rétablies en moins de {TARGET} s sur chaque partition",
         max(rf3["silence_par_partition_s"].values()) < TARGET),
        ("Un broker perdu, 1 copie : des envois en erreur, tous sur la partition du broker arrêté",
         rf1["erreurs"] > 0 and rf1["erreurs"] == rf1["erreurs_par_partition"][touched]),
        ("Un broker perdu, 1 copie : la partition touchée reste muette toute la panne",
         rf1["silence_par_partition_s"][touched] >= OUTAGE),
        ("Un broker perdu, 1 copie : aucun message acquitté perdu, le disque du broker ayant survécu",
         rf1["acquittes_absents"] == 0 and rf1["copies_max"] == 1),
    ]


def two_brokers_lost():
    b, _, _ = outage({ALL: (PATIENT, "all"), QUIT: (GIVE_UP, "all"), ONE: (GIVE_UP, "1")}, list(LOST),
                     LOST_BEFORE + LOST_OUTAGE + LOST_AFTER, LOST_BEFORE, LOST_OUTAGE)
    kept = next(p for p, v in b["etat"]["avant"][QUIT].items() if v["leader"] == 1)
    b["partition_du_broker_restant"] = kept
    # Journal de la partition du broker restant : numéro de séquence et époque du producteur de chaque écriture.
    dump = run("journal-partition", ["docker", "exec", NODES[1], "/opt/kafka/bin/kafka-dump-log.sh", "--print-data-log",
                                     "--files", f"/var/lib/kafka/data/{QUIT}-{kept}/00000000000000000000.log"])
    epoch, copies = None, {}
    for line in dump.splitlines():
        batch = re.match(r"baseOffset: .*?producerEpoch: (\d+)", line)
        record = re.search(r"\| offset: \d+ .*payload: (\d+)", line)
        if batch:
            epoch = batch[1]
        elif record:
            copies.setdefault(record[1], []).append(epoch)
    repeated = [epochs for epochs in copies.values() if len(epochs) > 1]
    journal = b["journal_partition"] = {
        "epoques_du_producteur": len({e for epochs in copies.values() for e in epochs}), "numeros_repetes": len(repeated),
        "copies_sous_des_epoques_differentes": all(len(set(epochs)) == len(epochs) for epochs in repeated)}
    safe, gave_up, weak = b[ALL], b[QUIT], b[ONE]
    return b, [
        ("Deux brokers perdus, acks=all : aucun message acquitté tant qu'il ne reste qu'un broker",
         safe["acquittes_entre_arret_et_relance"] == 0 and gave_up["acquittes_entre_arret_et_relance"] == 0),
        ("Deux brokers perdus, acks=all, producteur patient : aucune erreur, écritures rétablies après la relance",
         safe["erreurs"] == 0 and safe["acquittes"] == safe["envoyes"] and safe["ecritures_retablies_s"] is not None),
        ("Deux brokers perdus, acks=all, producteur patient : chaque message est dans le topic, une seule fois",
         safe["acquittes_absents"] == 0 and safe["copies_max"] == 1 and safe["relus"] == safe["envoyes"]),
        ("Deux brokers perdus, acks=all, abandon après 15 s : des envois en erreur, chaque message a une issue",
         gave_up["erreurs"] > 0 and gave_up["issues"] == gave_up["envoyes"]),
        ("Deux brokers perdus, acks=all, abandon après 15 s : aucun message acquitté perdu", gave_up["acquittes_absents"] == 0),
        ("Deux brokers perdus, acks=all, abandon après 15 s : chaque copie en trop porte une autre époque du producteur",
         journal["copies_sous_des_epoques_differentes"]),
        ("Deux brokers perdus : trois réplicas synchronisés après la relance", in_sync(b["etat"]["apres"][ALL])),
        ("Contre-épreuve, acks=1 : des messages sont acquittés avec une seule copie",
         weak["acquittes_entre_arret_et_relance"] > 0),
    ]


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
        run("veille", probe("watch", BOOTSTRAP, ",".join(TOPICS), 0.5, name=WATCHER))
        a, checks_a = one_broker_lost()
        b, checks_b = two_brokers_lost()
        run("topics-fin", kafka_cli("kafka-topics.sh", "--describe"))
        (RUN / "etat-topics.jsonl").write_text("\n".join(json.dumps(s) for s in lines(WATCHER)) + "\n", encoding="utf-8")
    finally:
        for node, name in NODES.items():
            (RUN / f"broker-{node}.log").write_text(quiet(["docker", "logs", name]), encoding="utf-8")
        cleanup()

    checks = checks_a + checks_b
    three = "3 copies, min.insync.replicas=2"
    results = {
        "execution_utc": STAMP,
        "parametres": {"brokers": 3, "partitions": PARTITIONS, "debit_par_s": RATE, "cible_s": TARGET,
                       "un_broker_perdu": {"avant_s": BEFORE, "panne_s": OUTAGE, "apres_s": AFTER, "abandon_producteur_s": TARGET,
                                           "topics": {RF3: three, RF1: "1 copie"}},
                       "deux_brokers_perdus": {"avant_s": LOST_BEFORE, "panne_s": LOST_OUTAGE, "apres_s": LOST_AFTER,
                                               "topics": {ALL: f"{three}, producteur acks=all, abandon après {PATIENT} s",
                                                          QUIT: f"{three}, producteur acks=all, abandon après {GIVE_UP} s",
                                                          ONE: f"{three}, producteur acks=1, abandon après {GIVE_UP} s"}}},
        "un_broker_perdu": a,
        "deux_brokers_perdus": b,
        "verifications": [{"verification": name, "ok": bool(ok)} for name, ok in checks],
        "statut": "OK" if all(ok for _, ok in checks) else "ECHEC",
        "etapes": STEPS,
    }
    (RUN / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    write_report(results)
    print(f"réplication Kafka : {results['statut']} ({RUN.name})")


def describe(state):
    return ", ".join(f"p{p} chef {v['leader'] if v['leader'] != -1 else 'aucun'} ISR {v['isr']}" for p, v in sorted(state.items()))


def table(phase, columns, rows):
    def delay(period):
        return lambda t: "{p50} / {p99} / {max}".format(**t["delai_acquittement_s"][period])

    def split(key):
        return lambda t: " / ".join(map(str, t[key].values()))

    known = {
        "envoyes": ("Messages envoyés", lambda t: t["envoyes"]),
        "acquittes": ("Acquittés", lambda t: t["acquittes"]),
        "erreurs": ("En erreur", lambda t: f"{t['erreurs']} {t['erreurs_par_code'] or ''}".strip()),
        "erreurs_partition": ("Erreurs par partition (0, 1, 2)", split("erreurs_par_partition")),
        "seul": ("Acquittés entre l'arrêt et la relance", lambda t: t["acquittes_entre_arret_et_relance"]),
        "seul_partition": ("Les mêmes, par partition (0, 1, 2)", split("acquittes_entre_arret_et_relance_par_partition")),
        "silence_partition": ("Plus long silence par partition (s)", split("silence_par_partition_s")),
        "silence_topic": ("Plus long silence du topic (s)", lambda t: t["silence_du_topic_s"]),
        "avant": ("Délai d'acquittement avant la panne, p50 / p99 / max (s)", delay("avant")),
        "pendant": ("Délai d'acquittement pendant la panne (s)", delay("pendant")),
        "apres": ("Délai d'acquittement après la relance (s)", delay("apres")),
        "retablies": ("Écritures rétablies sur les trois partitions (s après la relance)", lambda t: t["ecritures_retablies_s"]),
        "relus": ("Messages relus dans le topic", lambda t: f"{t['relus']} sur {t['relus_attendus']}"),
        "numeros": ("Numéros distincts relus", lambda t: t["numeros_relus"]),
        "absents": ("Acquittés absents du topic", lambda t: t["acquittes_absents"]),
        "acquittes_double": ("Acquittés présents plusieurs fois", lambda t: t["acquittes_en_double"]),
        "retrouves": ("En erreur, mais présents dans le topic", lambda t: t["erreurs_retrouvees_dans_le_topic"]),
        "erreurs_double": ("En erreur et présents plusieurs fois", lambda t: t["erreurs_en_double"]),
        "copies": ("Copies du message le plus répété", lambda t: t["copies_max"]),
    }
    return [f"| Mesure | {' | '.join(columns.values())} |", "|" + "---|" * (len(columns) + 1),
            *[f"| {known[row][0]} | {' | '.join(str(known[row][1](phase[topic])) for topic in columns)} |" for row in rows]]


def state_table(phase, columns):
    return [f"| État des partitions | {' | '.join(columns.values())} |", "|" + "---|" * (len(columns) + 1),
            *[f"| {label} | {' | '.join(describe(phase['etat'][key][topic]) for topic in columns)} |"
              for label, key in (("Avant l'arrêt", "avant"), ("Pendant la panne", "pendant"), ("Après la relance", "apres"))]]


def write_report(r):
    p, a, b = r["parametres"], r["un_broker_perdu"], r["deux_brokers_perdus"]
    pa, pb = p["un_broker_perdu"], p["deux_brokers_perdus"]
    victim, touched = a["brokers_arretes"][0], a["partition_touchee"]
    lost, kept = " et ".join(map(str, b["brokers_arretes"])), b["partition_du_broker_restant"]
    report = [
        "# Réplication Kafka à trois brokers — pannes de brokers pendant l'envoi (C1.4)",
        "",
        f"Exécution UTC : {r['execution_utc']}. Statut : **{r['statut']}**.",
        "",
        f"Cluster : trois brokers Kafka 3.9 en KRaft, chacun broker et contrôleur. Tous les topics ont {p['partitions']} "
        "partitions, et chaque broker en dirige une. Les producteurs envoient "
        f"{p['debit_par_s']} messages numérotés par seconde, partition imposée à tour de rôle. Après chaque panne, le "
        "topic est relu en entier et chaque numéro y est compté.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c['verification']} | {'OK' if c['ok'] else 'ÉCHEC'} |" for c in r["verifications"]],
        "",
        "## Un broker perdu : 3 copies contre 1",
        "",
        f"Deux topics : `{RF3}` ({pa['topics'][RF3]}) et `{RF1}` ({pa['topics'][RF1]}, le réglage du compose de "
        "démonstration). Un producteur par topic, `acks=all` et idempotence comme `produce_orders.py`, qui abandonne un "
        f"message après {pa['abandon_producteur_s']} s. Après {pa['avant_s']} s, le broker {victim}, contrôleur actif à ce "
        f"moment, est tué (`docker kill`, sans arrêt propre). Il dirigeait la partition {touched} de chaque topic. Il "
        f"reste arrêté {a['panne_s']} s, puis est relancé sur son disque. Tuer le contrôleur est le pire cas d'une panne "
        "simple : la bascule comprend l'élection d'un nouveau contrôleur.",
        "",
        *table(a, {RF3: "3 copies", RF1: "1 copie"},
               ["envoyes", "acquittes", "erreurs", "erreurs_partition", "silence_partition", "silence_topic", "avant",
                "pendant", "apres", "relus", "absents", "copies"]),
        "",
        "Le silence d'une partition est le plus long intervalle entre deux acquittements : c'est la durée pendant "
        "laquelle le producteur n'a rien pu y écrire. Un message est rangé « pendant la panne » s'il a été envoyé "
        "avant la relance et que son issue est arrivée après l'arrêt. Avant la panne, le p99 comprend la première "
        "seconde d'envoi, où le producteur ouvre ses connexions.",
        "",
        "À 3 copies, les trois partitions se taisent, pas seulement celle que dirigeait le broker arrêté : avec "
        "`acks=all`, les deux autres chefs attendent ce broker tant qu'il compte parmi les réplicas synchronisés. Le "
        "contrôleur ne le déclare perdu qu'après 9 s sans signe de vie (`broker.session.timeout.ms`, valeur par "
        "défaut), et il faut d'abord en élire un nouveau quand c'est lui qui tombe. À 1 copie, les messages en erreur "
        f"sont ceux que le producteur a abandonnés après {pa['abandon_producteur_s']} s ; ceux envoyés ensuite ont "
        "attendu la relance.",
        "",
        "| Bascule du topic à 3 copies | Valeur |",
        "|---|---|",
        f"| Broker arrêté sorti des réplicas synchronisés | {a['replica_retire_s']} s après l'arrêt |",
        f"| Nouveau chef pour la partition {touched} | {a['nouveau_chef_s']} s après l'arrêt |",
        f"| Retour à trois réplicas synchronisés | {a['resynchronisation_s']} s après la relance |",
        "",
        *state_table(a, {RF3: "3 copies", RF1: "1 copie"}),
        "",
        "## Deux brokers perdus sur trois",
        "",
        "Trois topics à 3 copies et `min.insync.replicas=2`, un producteur chacun : `acks=all` avec idempotence et un "
        f"abandon après {PATIENT} s, plus long que la panne, comme `produce_orders.py` ; le même avec un abandon après "
        f"{GIVE_UP} s ; et `acks=1` avec un abandon après {GIVE_UP} s, la contre-épreuve. Après {pb['avant_s']} s, les "
        f"brokers {lost} sont tués ensemble ; il ne reste que le broker 1, qui dirige la partition {kept}. Ils restent "
        f"arrêtés {b['panne_s']} s, puis sont relancés.",
        "",
        *table(b, {ALL: "acks=all, patient", QUIT: f"acks=all, abandon {GIVE_UP} s", ONE: "acks=1 (contre-épreuve)"},
               ["envoyes", "acquittes", "erreurs", "erreurs_partition", "seul", "seul_partition", "retablies", "relus",
                "numeros", "absents", "acquittes_double", "retrouves", "erreurs_double", "copies"]),
        "",
        f"« Entre l'arrêt et la relance » compte les acquittements reçus plus de {MARGIN} s après l'arrêt du second "
        "broker et avant la première relance : à ce moment, un message acquitté n'existe qu'en un exemplaire. En "
        "`acks=all`, il ne doit y en avoir aucun. En `acks=1`, le broker restant acquitte seul ce qu'il écrit sur la "
        "partition qu'il dirige : ces messages auraient disparu avec son disque.",
        "",
        "Le producteur patient garde ses messages jusqu'au retour des brokers : aucune erreur, et chaque message une "
        f"seule fois. Celui qui abandonne après {GIVE_UP} s ne perd aucun message acquitté, mais le topic contient des "
        "doublons, y compris de messages acquittés. Le broker restant avait écrit ces messages dans son journal sans "
        "pouvoir les confirmer. À chaque abandon, le producteur repart avec une nouvelle époque et renvoie ce qu'il "
        "a encore en attente ; or le broker ne reconnaît un renvoi qu'à l'intérieur d'une même époque. Le journal de la "
        f"partition {kept} de `{QUIT}`, lu sur le broker restant (`kafka-dump-log`), le montre : "
        f"{b['journal_partition']['epoques_du_producteur']} époques du producteur, {b['journal_partition']['numeros_repetes']} "
        "numéros écrits plusieurs fois, chaque copie sous une époque différente. Une erreur d'envoi ne veut donc pas "
        "dire « non écrit », et l'idempotence du producteur ne tient que tant qu'il n'abandonne pas : c'est pour cela "
        "que les flux en aval dédoublonnent par `event_id`.",
        "",
        *state_table(b, {ALL: "acks=all, patient", QUIT: f"acks=all, abandon {GIVE_UP} s", ONE: "acks=1"}),
        "",
        "Pendant cette panne, l'état est celui qu'annonce le broker restant. Avec deux nœuds sur trois arrêtés, il n'y "
        "a plus de majorité de contrôleurs pour retirer un broker des réplicas synchronisés ni pour élire un chef. La "
        "perte de la majorité et le manque de réplicas arrivent donc ensemble, et la preuve ne les sépare pas : il "
        "faudrait des contrôleurs sur des nœuds à part.",
        "",
        f"Trois réplicas de nouveau synchronisés {b['resynchronisation_s']} s après la relance.",
        "",
        "L'état des partitions est relevé toutes les 0,5 s auprès d'un broker joignable : les délais de bascule sont "
        "lus à cette précision.",
        "",
        "Fichiers : `acquittements-<topic>.jsonl` (une ligne par message : envoi, issue, erreur), `etat-topics.jsonl` "
        "(chef et réplicas synchronisés de chaque partition), `broker-<n>.log`, un `.log` par commande lancée, dont "
        "le journal de partition, `results.json`.",
    ]
    (RUN / "rapport.md").write_text("\n".join(report) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
