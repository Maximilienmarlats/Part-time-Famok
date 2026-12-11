"""Jeu de données FICTIF réaliste, centré sur la date du jour, pour la démonstration et les essais de l'admin.

    # Local : l'EPITECH fictif tourne, le serveur Famoco est ARRÊTÉ (ses tâches de fond fermeraient les appels
    # passés pendant qu'on les crée).
    set -a; . ./.env; set +a
    python -m scripts.fake_data
    # Docker
    docker compose stop famoco && docker compose run --rm famoco python -m scripts.fake_data && docker compose start famoco

Ce qui est créé (détail : docs/DONNEES_FICTIVES.md) :
- chez EPITECH, par son API (comme l'admin) : 4 salles, 48 étudiants en 3 promotions, 6 semaines de cours (4 passées,
  2 à venir) et leurs inscriptions ;
- chez Famoco, par le code du service et une horloge simulée qui rejoue les 4 dernières semaines : 4 terminaux et
  leurs jetons, des badges encadrants, les appels (retards, scans hors ligne, présences sans carte, sorties, appels
  oubliés fermés par le serveur), les corrections de la pédagogie, les alertes d'absences, les récaps hebdomadaires du
  parc, la santé des terminaux et un journal d'audit cohérent (chaîné avec AUDIT_KEY : « Journal intact » dans l'admin).

Aucun e-mail ne part : un expéditeur simulé, en mémoire, remplace SMTP (les alertes « envoyées » sont fictives).
Noms inventés, adresses en .example (RFC 2606). Une seule fois par base (marqueur fake-v1) ; pour recommencer,
repartir de bases vides (docs/DONNEES_FICTIVES.md).
"""
import argparse
import logging
import os
import random
import smtplib
import sys
import unicodedata
import uuid
from datetime import date, datetime, time, timedelta, timezone

import httpx

from common.database import connect
from common.errors import DomainError
from common.security import client_ip_var, request_id_var
from famoco_api import fleet_report
from famoco_api.absence_alerts import AbsenceAlerts
from famoco_api.attendance import AttendanceService
from famoco_api.audit_log import AuditLog
from famoco_api.auth import issue_device_token
from famoco_api.config import Settings
from famoco_api.epitech_client import HttpEpitechClient
from famoco_api.main import initialize
from famoco_api.qr_start import zone
from famoco_api.schemas import FamocoCreate
from famoco_api.service import FamocoService
from famoco_api.supervisors import ActivityOptions, Supervisors

MARKER = "fake-v1"
MARKER_ROOM = "Lab Réseaux"          # présent chez EPITECH = données fictives déjà créées de ce côté
PAST_DAYS, FUTURE_DAYS = 28, 14
ADMIN_IP, AUDITOR_IP = "10.12.0.5", "10.12.0.9"

NEW_ROOMS = ("A103", "B202", "Hub Innovation", MARKER_ROOM)
# Terminal -> (nom, salle). 1 à 4 viennent de la démo ; le 8 n'a jamais reçu de jeton (terminal de prêt).
NEW_FAMOCOS = {5: ("Famoco Saint-Denis 05 — fictif", "B202"), 6: ("Famoco Saint-Denis 06 — fictif", "Hub Innovation"),
               7: ("Famoco Saint-Denis 07 — fictif", MARKER_ROOM), 8: ("Famoco de prêt 08 — fictif", "A103")}
DEMO_FAMOCOS = {1: "A101", 2: "A101", 3: "A102", 4: "B201"}
ROOM_OF_FAMOCO = {**DEMO_FAMOCOS, **{famoco_id: room for famoco_id, (_, room) in NEW_FAMOCOS.items()}}
TERMINAL_IPS = {1: "10.12.1.11", 2: "10.12.1.12", 3: "10.12.1.13", 4: "10.12.1.14", 5: "10.12.1.15", 6: "10.12.1.16",
                7: "10.12.1.17"}

STAFF = {"camille": "camille.pedago@pedago.example", "yanis": "yanis.encadrant@pedago.example",
         "maeva": "maeva.aer@pedago.example", "theo": "theo.pedago@pedago.example"}
SUPERVISORS = (("Camille Pédago", "camille"), ("Yanis Encadrant", "yanis"), ("Maëva Aer", "maeva"),
               ("Théo Pédago", "theo"))
COHORTS = {
    "Tek1": {"size": 18, "rooms": ("A101", "A102"), "demo": (1, 2), "courses": (
        ("Atelier C — pointeurs", "camille"), ("Unix et shell", "yanis"), ("Algorithmique — tris", "camille"),
        ("Méthodologie de projet", "maeva"), ("Workshop Git", "yanis"), ("Anglais technique", None))},
    "Tek2": {"size": 16, "rooms": ("B201", "B202"), "demo": (3, 4), "courses": (
        ("C++ — programmation objet", "theo"), ("Réseau — sockets", "yanis"), ("Bases de données SQL", "theo"),
        ("Projet web — API REST", "maeva"), ("Sécurité applicative", "yanis"))},
    "Tek3": {"size": 14, "rooms": ("Hub Innovation", MARKER_ROOM), "demo": (), "courses": (
        ("Suivi de projet de fin d'études", "maeva"), ("Docker et déploiement", "theo"),
        ("Architecture logicielle", "theo"), ("Revue de code", "camille"), ("Innovation — pitch", "maeva"),
        ("Atelier machine learning", "camille"))},
}
# Aujourd'hui, salles fixées pour rester cohérent avec l'état du parc : B202 (terminal éteint depuis hier soir) reste
# vide, A102 (NFC coupé à 13 h) n'a plus de cours l'après-midi.
TODAY_ROOMS = {"Tek1": "A101", "Tek2": "B201", "Tek3": MARKER_ROOM}
EXIT_SCAN_COURSES = {"Suivi de projet de fin d'études", "Soutenance de projet"}
SLOTS = ((time(8, 30), time(10, 30)), (time(10, 45), time(12, 30)), (time(13, 30), time(15, 30)),
         (time(15, 45), time(17, 45)))
FIRST_NAMES = ("Lucas", "Léa", "Enzo", "Chloé", "Nathan", "Emma", "Mathis", "Inès", "Noah", "Jade", "Ethan", "Manon",
               "Kylian", "Océane", "Rayan", "Camille", "Matéo", "Lana", "Tom", "Sarah", "Hugo", "Maëlys", "Théo",
               "Anaïs", "Yanis", "Clara", "Axel", "Louna", "Nolan", "Zoé", "Dylan", "Mélissa", "Kenzo", "Laura",
               "Ilan", "Marine", "Loïc", "Julie", "Jordan", "Elsa", "Kévin", "Morgane", "Bryan", "Audrey", "Samuel",
               "Noémie", "Florian", "Cindy")
LAST_NAMES = ("Hoarau", "Payet", "Grondin", "Fontaine", "Rivière", "Nativel", "Técher", "Boyer", "Robert", "Maillot",
              "Lebon", "Turpin", "Damour", "Ethève", "Huet", "Clain", "Lauret", "Picard", "Morel", "Dijoux", "Sautron",
              "Bègue", "Mussard", "Baret", "Gonthier", "Ramoune", "Vitry", "Cadet", "Lallemand", "Ferrère", "Valentin",
              "Bertil", "Mondon", "Jauze", "Pothin", "Vienne", "Rivet", "Domitile", "Fontaine-Payet", "Sinama",
              "Lacaille", "Moutoussamy", "Ah-Hot", "Boulanger", "Corré", "Esparon", "Lépinay", "Narayanin")
JUSTIFICATIONS = ("Certificat médical transmis à la pédagogie", "Convocation officielle (justificatif reçu)",
                  "Alerte cyclonique : transports suspendus", "Grève des transports, attestation fournie",
                  "Rendez-vous médical, justificatif reçu")
RECOGNIZED = "Carte oubliée, présence constatée par l'encadrant"


class SeedRefused(Exception):
    """Bases dans un état où le remplissage n'a pas de sens (déjà remplies, ou pas neuves)."""


class Clock:
    """Horloge simulée partagée par tous les services : chaque événement s'exécute « à son heure »."""

    def __init__(self, now: datetime):
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class SimulatedMailer:
    """Remplace SMTP : rien ne part. Une panne simulée (un après-midi) montre les échecs puis la reprise."""

    def __init__(self, clock: Clock, outage: tuple[datetime, datetime]):
        self.clock, self.outage, self.sent = clock, outage, 0

    def send(self, to, subject, body, reply_to=None, html=None, inline_images=()):
        if self.outage[0] <= self.clock() < self.outage[1]:
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed (panne simulée)")
        self.sent += 1


def ascii_slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return "".join(c if c.isalnum() else "-" for c in plain.lower()).strip("-")


def utc(day: date, moment: time, local) -> datetime:
    return datetime.combine(day, moment, tzinfo=local).astimezone(timezone.utc)


def seconds(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


# ====================================================================== EPITECH (par son API)

class Epitech:
    """Écriture dans l'EPITECH fictif avec la clé d'administration (`http` : client injecté par les tests)."""

    def __init__(self, url: str = "", key: str = "", http: httpx.Client | None = None):
        self.http = http or httpx.Client(base_url=url, timeout=20, follow_redirects=False,
                                         headers={"Authorization": f"Bearer {key}"})

    def post(self, path: str, body: dict) -> dict:
        response = self.http.post(path, json=body)
        if response.status_code != 201:
            sys.exit(f"EPITECH {path} : {response.status_code} {response.text[:300]}")
        return response.json()

    def all(self, path: str) -> list[dict]:
        rows = []
        while True:
            response = self.http.get(path, params={"limit": 500, "offset": len(rows)})
            if response.status_code != 200:
                sys.exit(f"EPITECH {path} : {response.status_code} {response.text[:300]}")
            page = response.json()
            rows += page
            if len(page) < 500:
                return rows


def plan_students(rng: random.Random) -> list[dict]:
    names = rng.sample([(first, last) for first in FIRST_NAMES for last in LAST_NAMES],
                       sum(c["size"] for c in COHORTS.values()))
    students, used_cards = [], set()
    for cohort, spec in COHORTS.items():
        for _ in range(spec["size"]):
            first, last = names.pop()
            card = "04" + rng.randbytes(6).hex().upper()  # UID NFC 7 octets (NXP), comme le lit le terminal
            while card in used_cards:
                card = "04" + rng.randbytes(6).hex().upper()
            used_cards.add(card)
            row = {"nom": f"{first} {last}", "student_card_id": card, "cohort": cohort}
            if rng.random() > 0.08:  # quelques étudiants sans adresse : alerte « non envoyée »
                row["email"] = f"{ascii_slug(first)}.{ascii_slug(last)}@etudiants.example"
            students.append(row)
    fragile = []  # 2 étudiants « fragiles » par promotion : ce sont eux qui déclenchent les alertes d'absences
    for cohort in COHORTS:
        fragile += rng.sample([s for s in students if s["cohort"] == cohort], 2)
    fragile[2].pop("email", None)  # une alerte « non envoyée » : aucune adresse connue chez EPITECH
    for row in students:
        row["presence"], row["late"] = (0.74, 0.22) if row in fragile else (round(rng.uniform(0.9, 0.99), 2), 0.08)
    return students


def plan_activities(rng: random.Random, today: date, local) -> list[dict]:
    activities = []
    for offset in range(-PAST_DAYS, FUTURE_DAYS + 1):
        day = today + timedelta(days=offset)
        if day.weekday() == 5 and -7 <= offset < 0:  # le samedi dernier : hackathon des Tek3
            activities.append({"nom": "Hackathon Tek3", "cohort": "Tek3", "room": "Hub Innovation", "staff": "maeva",
                               "starts_at": utc(day, time(9, 0), local), "ends_at": utc(day, time(17, 0), local)})
        if day.weekday() >= 5:
            continue
        for cohort, spec in COHORTS.items():
            morning = rng.choice((0, 1))
            slots = [morning] + ([rng.choice((2, 3))] if rng.random() < 0.85 else [])
            if day == today:  # aujourd'hui : un cours l'après-midi (en cours ou à venir selon l'heure)
                slots = [morning, 2 if cohort != "Tek3" else 3]
            for slot in slots:
                nom, staff = rng.choice(spec["courses"])
                room = rng.choice(spec["rooms"])
                if cohort == "Tek2" and day.weekday() == 4 and slot < 2:  # soutenances du vendredi : salle de prêt
                    nom, staff, room = "Soutenance de projet", "maeva", "A103"
                if day == today and (slot >= 2 or cohort == "Tek2"):
                    room = TODAY_ROOMS[cohort]
                begin, end = SLOTS[slot]
                activities.append({"nom": nom, "cohort": cohort, "room": room, "staff": staff,
                                   "starts_at": utc(day, begin, local), "ends_at": utc(day, end, local)})
    return activities


def fill_epitech(epitech: Epitech, rng: random.Random, today: date, local) -> dict:
    rooms = {r["nom"]: r["id"] for r in epitech.all("/rooms")}
    if MARKER_ROOM in rooms:
        raise SeedRefused("EPITECH contient déjà les données fictives mais Famoco non : repartir de deux bases vides "
                          "(docs/DONNEES_FICTIVES.md).")
    for nom in NEW_ROOMS:
        rooms[nom] = epitech.post("/rooms", {"nom": nom})["id"]
    students = plan_students(rng)
    for row in students:
        body = {k: row[k] for k in ("nom", "student_card_id", "email") if k in row}
        row["id"] = epitech.post("/students", body)["id"]
    demo = {s["id"]: s for s in epitech.all("/students") if s["student_card_id"].startswith("DEMO-CARD-")}
    for cohort, spec in COHORTS.items():  # étudiants de la démo (Alice, Noé, Lina, Sam) rattachés à une promotion
        for student_id in spec["demo"]:
            if student_id in demo:
                students.append({**demo[student_id], "cohort": cohort, "presence": 0.95, "late": 0.08})
    activities = plan_activities(rng, today, local)
    for activity in activities:
        body = {"nom": activity["nom"], "room_id": rooms[activity["room"]],
                "starts_at": activity["starts_at"].isoformat(), "ends_at": activity["ends_at"].isoformat()}
        if activity["staff"]:
            body["responsable_email"] = STAFF[activity["staff"]]
        activity["id"], activity["room_id"] = epitech.post("/activities", body)["id"], rooms[activity["room"]]
        activity["students"] = [s for s in students if s["cohort"] == activity["cohort"]]
        for student in activity["students"]:
            epitech.post("/registrations", {"student_id": student["id"], "activity_id": activity["id"]})
    registrations = sum(len(a["students"]) for a in activities)
    print(f"EPITECH : {len(NEW_ROOMS)} salles, {len(students)} étudiants rattachés, {len(activities)} activités, "
          f"{registrations} inscriptions")
    return {"rooms": rooms, "students": students, "activities": activities}


# ====================================================================== Famoco (code du service, horloge simulée)

class Simulation:
    def __init__(self, settings: Settings, epitech: HttpEpitechClient, now: datetime, rng: random.Random):
        self.settings, self.epitech, self.rng, self.now = settings, epitech, rng, now
        self.local = zone(settings.alert_timezone)
        self.clock = Clock(now - timedelta(days=PAST_DAYS + 2))
        self.audit = AuditLog(settings.db_path, settings.audit_key, clock=self.clock)
        outage_day = (now - timedelta(days=9)).astimezone(self.local).date()
        self.mailer = SimulatedMailer(self.clock, (utc(outage_day, time(12, 0), self.local),
                                                   utc(outage_day, time(19, 0), self.local)))
        self.alerts = AbsenceAlerts(settings, epitech, self.mailer, self.audit, self.clock)
        self.supervisors = Supervisors(settings, self.audit)
        self.service = AttendanceService(settings, epitech, self.clock, self.audit, self.alerts, self.supervisors)
        self.events: list[tuple[datetime, int, object]] = []
        self.sessions: dict[int, int] = {}  # activité -> appel
        self.badges: dict[str, str] = {}    # encadrant -> badge
        self.battery = {f: 100 for f in TERMINAL_IPS}
        self.incidents = self.plan_incidents()

    def plan_incidents(self) -> list[tuple]:
        """(terminal, début, fin, nature, valeur) : ce que montreront les récaps hebdomadaires et la page Sécurité."""
        today = self.now.astimezone(self.local).date()
        monday = today - timedelta(days=today.weekday())   # lundi de cette semaine
        previous = monday - timedelta(days=7)
        def at(day, hour, minute=0):
            return utc(day, time(hour, minute), self.local)
        return [
            (3, at(previous - timedelta(days=1), 19), at(previous, 8, 10), "nfc", 0),        # NFC coupé le week-end
            (7, at(monday - timedelta(days=2), 18), at(monday, 9, 30), "battery", 9),        # pas rechargé le week-end
            (5, at(today - timedelta(days=1), 18, 40), self.now + timedelta(days=1), "silent", None),  # éteint hier soir
            (3, at(today, 13), self.now + timedelta(days=1), "nfc", 0),                       # NFC coupé ce midi
        ]

    def incident(self, famoco_id: int, nature: str):
        moment = self.clock()
        return next((value for f, start, end, kind, value in self.incidents
                     if f == famoco_id and kind == nature and start <= moment < end), False)

    # -------------------------------------------------------------- outils
    def at(self, moment: datetime, action, ip: str | None = None):
        """Programme une action à son heure ; rien après « maintenant » (le vrai serveur prendra le relais)."""
        if moment < self.now - timedelta(seconds=1):
            self.events.append((moment, len(self.events), (action, ip)))

    def run(self) -> list[str]:
        """Rejoue les événements dans l'ordre chronologique. Renvoie les refus métier rencontrés (attendu : aucun)."""
        refused = []
        for moment, _, (action, ip) in sorted(self.events, key=lambda e: (e[0], e[1])):
            self.clock.now = moment
            request_id_var.set(uuid.uuid4().hex)  # comme une vraie requête : identifiant dans le journal d'audit
            client_ip_var.set(ip)
            try:
                action()
            except DomainError as error:
                refused.append(f"{seconds(moment)} : {error.status} {error.detail}")
        request_id_var.set("-")
        client_ip_var.set(None)
        return refused

    def sql(self, statement: str, values=()):
        with connect(self.settings.db_path) as connection:
            connection.execute(statement, values)

    def touch(self, famoco_id: int, drain: int = 0):
        """Requête du terminal : « vu à », et état envoyé par l'application (batterie qui baisse en journée)."""
        if self.incident(famoco_id, "silent") is not False:
            return
        self.battery[famoco_id] = max(5, self.battery[famoco_id] - drain)
        battery = self.incident(famoco_id, "battery") or self.battery[famoco_id]
        nfc = 0 if self.incident(famoco_id, "nfc") is not False else 1
        moment = seconds(self.clock())
        self.sql("UPDATE famocos SET last_seen_at = ?, last_seen_ip = ?, battery_percent = ?, charging = 0, "
                 "nfc_enabled = ?, app_version = ?, health_at = ? WHERE id = ?",
                 (moment, TERMINAL_IPS[famoco_id], battery, nfc, "0.3.0" if famoco_id == 4 else "0.4.0", moment,
                  famoco_id))

    def refresh_presence(self):
        """L'application envoie son état toutes les 5 min : chaque terminal allumé a été vu il y a quelques minutes."""
        moment = self.clock()
        for famoco_id in TERMINAL_IPS:
            if self.incident(famoco_id, "silent") is False:
                self.clock.now = moment - timedelta(minutes=self.rng.randint(1, 4))
                self.touch(famoco_id)
        self.clock.now = moment

    def morning_heartbeat(self, famoco_id: int):
        self.battery[famoco_id] = self.rng.randint(78, 100)  # rechargé la nuit sur son socle
        self.touch(famoco_id)

    # -------------------------------------------------------------- mise en service (il y a 30 jours)
    def setup(self, rooms: dict):
        famocos = FamocoService(self.settings, self.epitech)
        for famoco_id, (nom, room) in NEW_FAMOCOS.items():
            created = famocos.create(FamocoCreate(nom=nom, room_id=rooms[room]))
            if created["id"] != famoco_id:
                raise SeedRefused(f"Base Famoco inattendue : « {nom} » a reçu l'id {created['id']} (attendu {famoco_id})")
            self.audit.record("famoco.created", "admin", f"famoco:{famoco_id}", ADMIN_IP, {"room_id": rooms[room]})
        for famoco_id in TERMINAL_IPS:
            issue_device_token(self.settings.db_path, famoco_id, self.audit, "admin", ADMIN_IP)
            self.sql("UPDATE famocos SET device_token_issued_at = ? WHERE id = ?", (seconds(self.clock()), famoco_id))
        for nom, key in SUPERVISORS:
            self.badges[key] = "04" + self.rng.randbytes(6).hex().upper()
            self.supervisors.add(nom, self.badges[key], "admin")
        self.sql("UPDATE supervisors SET created_at = ?", (seconds(self.clock()),))

    # -------------------------------------------------------------- un appel
    def terminal_for(self, activity: dict) -> int | None:
        candidates = [f for f, room in ROOM_OF_FAMOCO.items() if room == activity["room"] and f in TERMINAL_IPS]
        if not candidates:
            return None  # salle sans terminal en service (A103) : aucun appel possible
        return candidates[0] if len(candidates) == 1 or self.rng.random() < 0.8 else candidates[1]

    def plan_call(self, activity: dict, exit_scan: bool):
        famoco_id = self.terminal_for(activity)
        starts, ends = activity["starts_at"], activity["ends_at"]
        if famoco_id is None or starts - timedelta(minutes=15) > self.now:
            return  # pas de terminal en service dans la salle, ou activité à venir
        if ends <= self.now and self.rng.random() < 0.03:
            return  # séance passée sans appel (personne ne l'a lancé)
        rng, ip, room_id = self.rng, TERMINAL_IPS[famoco_id], activity["room_id"]
        opened = min(starts - timedelta(minutes=rng.randint(2, 12)), self.now - timedelta(seconds=30))
        if opened < starts - timedelta(minutes=15):
            return  # fenêtre d'appel ouverte il y a moins de 30 s : le vrai serveur prendra le relais
        badge = self.badges["camille" if activity["cohort"] == "Tek1" else "yanis"] if rng.random() < 0.3 else None
        actor = f"famoco:{famoco_id}"

        def start():
            self.touch(famoco_id, drain=2)
            session, _ = self.service.start(famoco_id, activity["id"], auto=badge is None, supervisor_card=badge)
            self.sessions[activity["id"]] = session["id"]
        self.at(opened, start, ip)

        offline_window = (starts, starts + timedelta(minutes=20)) if rng.random() < 0.06 else None
        for student in activity["students"]:
            if rng.random() > student["presence"]:
                continue  # absent : deviendra « absent » à la fin de l'appel
            late = rng.random() < student["late"]
            arrival = starts + (timedelta(minutes=rng.randint(11, 45)) if late else
                                timedelta(minutes=rng.randint(-8, 9), seconds=rng.randint(0, 59)))
            arrival = max(arrival, opened + timedelta(seconds=20))
            if rng.random() < 0.02:  # carte oubliée : l'encadrant valide sur le terminal
                card = self.badges["maeva" if activity["cohort"] == "Tek3" else "camille"]
                self.at(arrival + timedelta(minutes=2), lambda s=student, c=card: self.service.manual(
                    self.sessions[activity["id"]], s["id"], room_id, actor, famoco_id, c), ip)
            elif offline_window and offline_window[0] <= arrival < offline_window[1]:  # coupure Wi-Fi : envoi groupé
                self.at(offline_window[1] + timedelta(minutes=2), lambda s=student, t=arrival: self.service.scan(
                    self.sessions[activity["id"]], s["student_card_id"], room_scope=room_id, read_at=t, actor=actor), ip)
            else:
                self.at(arrival, lambda s=student: self.service.scan(
                    self.sessions[activity["id"]], s["student_card_id"], room_scope=room_id, actor=actor), ip)
            if exit_scan:
                early = rng.random() < 0.12
                leave = ends - timedelta(minutes=rng.randint(15, 50) if early else rng.randint(-3, 5))
                if leave > arrival + timedelta(minutes=5):
                    self.at(leave, lambda s=student: self.service.exit_scan(
                        self.sessions[activity["id"]], s["student_card_id"], room_scope=room_id), ip)

        if rng.random() < 0.05:  # appel oublié : le serveur le termine AUTO_CLOSE_AFTER_MINUTES après la fin
            def auto_close():
                self.service.auto_close_overdue()
                self.alerts.dispatch()
            self.at(ends + timedelta(minutes=self.settings.auto_close_after_minutes, seconds=40), auto_close)
            self.plan_corrections(activity)
            return
        closing_badge = self.badges["yanis"] if rng.random() < 0.15 else None

        def close():
            self.touch(famoco_id, drain=3)
            self.service.close(self.sessions[activity["id"]], room_scope=room_id, closed_by=actor,
                               supervisor_card=closing_badge, famoco_id=famoco_id)
            self.alerts.dispatch()  # comme la route : e-mails envoyés juste après la réponse
        self.at(ends + timedelta(minutes=rng.randint(0, 12)), close, ip)
        self.plan_corrections(activity)

    def plan_corrections(self, activity: dict):
        """La pédagogie traite les justificatifs 1 à 3 jours après (heures de bureau)."""
        day = (activity["ends_at"] + timedelta(days=self.rng.randint(1, 3))).astimezone(self.local).date()
        moment = utc(day, time(self.rng.randint(9, 16), self.rng.randint(0, 59)), self.local)

        def correct():
            session_id = self.sessions.get(activity["id"])
            if session_id is None:
                return
            for record in self.service.get(session_id)["records"]:
                if record["status"] != "absent" or record["justified"]:
                    continue
                draw = self.rng.random()
                if draw < 0.4:
                    self.service.correct(session_id, record["student_id"], "justified",
                                         self.rng.choice(JUSTIFICATIONS), "admin")
                elif draw < 0.45:
                    self.service.correct(session_id, record["student_id"], "present", RECOGNIZED, "admin")
            self.alerts.dispatch()
        self.at(moment, correct, ADMIN_IP)

    # -------------------------------------------------------------- vie du parc et du campus
    def plan_campus_life(self, activities: list[dict]):
        rng, local = self.rng, self.local
        day = (self.clock() + timedelta(days=1)).astimezone(local).date()
        while day <= self.now.astimezone(local).date():
            for famoco_id in TERMINAL_IPS:
                self.at(utc(day, time(7, 50 + famoco_id), local), lambda f=famoco_id: self.morning_heartbeat(f),
                        TERMINAL_IPS[famoco_id])
            self.at(utc(day, time(18, 35), local), self.refresh_presence)  # derniers signes de vie avant la nuit
            if day.weekday() == 0:  # récap hebdomadaire publié par la tâche de fond le lundi matin
                def weekly():
                    self.refresh_presence()
                    fleet_report.maybe_publish_scheduled(self.settings, self.epitech, self.audit, self.clock)
                self.at(utc(day, time(self.settings.fleet_report_hour, 5), local), weekly)
            day += timedelta(days=1)
        today = self.now.astimezone(local).date()
        options = ActivityOptions(self.settings, self.epitech, self.audit)

        def exit_scan_on(activity):
            options.set(activity["id"], True, "admin")
            self.sql("UPDATE activity_options SET updated_at = ? WHERE activity_id = ?",
                     (seconds(self.clock()), activity["id"]))
        for activity in activities:  # pointage de sortie des suivis de projet et des soutenances
            if activity["nom"] in EXIT_SCAN_COURSES:
                self.at(self.clock() + timedelta(hours=2), lambda a=activity: exit_scan_on(a), ADMIN_IP)

        def renew_token():  # A102 réinstallé : jeton renouvelé
            issue_device_token(self.settings.db_path, 3, self.audit, "admin", ADMIN_IP)
            self.sql("UPDATE famocos SET device_token_issued_at = ? WHERE id = 3", (seconds(self.clock()),))
        previous_monday = today - timedelta(days=today.weekday() + 7)
        self.at(utc(previous_monday, time(10, 20), local), renew_token, ADMIN_IP)
        self.at(utc(today - timedelta(days=5), time(17, 10), local), lambda: self.supervisors.deactivate(
            next(s["id"] for s in self.supervisors.list() if s["nom"] == "Théo Pédago"), "admin"), ADMIN_IP)
        for days_ago, hour in ((19, 7), (11, 22), (3, 2)):
            for attempt in range(rng.randint(2, 4)):
                self.at(utc(today - timedelta(days=days_ago), time(hour, 14 + attempt), local), lambda: self.audit.record(
                    "auth.failed", "anonyme", None, "10.12.4.37",
                    {"method": "GET", "path": "/famocos", "reason": "clé invalide"}), "10.12.4.37")
        self.at(utc(today - timedelta(days=8), time(9, 3), local), lambda: self.audit.record(
            "device.ip_changed", "famoco:6", "famoco:6", "10.12.2.40", {"previous_ip": TERMINAL_IPS[6]}), "10.12.2.40")
        for days_ago in (16, 6):
            self.at(utc(today - timedelta(days=days_ago), time(8, 41), local), lambda: self.audit.record(
                "supervisor.badge_refused", "famoco:4", None, TERMINAL_IPS[4], {"action": "ouvrir l'appel"}),
                TERMINAL_IPS[4])

        def export(activity, actor, ip):
            session_id = self.sessions.get(activity["id"])
            if session_id:  # export CSV d'un appel par la pédagogie (admin) ou la scolarité (auditeur)
                self.audit.record("export.csv", actor, f"session:{session_id}", ip, {"rows": len(activity["students"])})
        exported = [a for a in activities if a["ends_at"] < self.now - timedelta(days=2)][-8:]
        for index, activity in enumerate(exported[::2]):
            actor, ip = ("auditor", AUDITOR_IP) if index == 1 else ("admin", ADMIN_IP)
            self.at(activity["ends_at"] + timedelta(days=1, hours=2), lambda a=activity, w=actor, i=ip: export(a, w, i), ip)

        def manual_report():
            self.refresh_presence()
            fleet_report.publish(self.settings, self.epitech, self.audit, self.clock, trigger="manual", actor="admin")
        self.at(utc(today, time(9, 15), local), manual_report, ADMIN_IP)

    def final_fleet_state(self):
        """État des terminaux « maintenant », cohérent avec les incidents : NFC coupé (A102), éteint (B202),
        batterie à plat (Lab Réseaux), application pas à jour (B201), en charge (Hub), batterie faible (A101)."""
        self.clock.now = self.now
        self.battery.update({1: 82, 2: 14, 3: 67, 4: 55, 6: 100, 7: 8})
        self.refresh_presence()
        self.sql("UPDATE famocos SET charging = 1 WHERE id = 6")


# ====================================================================== programme

def famoco_running(url: str) -> bool:
    """Un serveur répond-il à cette adresse ? (200, ou 503 si EPITECH est arrêté : dans les deux cas il tourne.)"""
    try:
        httpx.get(f"{url}/health", timeout=1.5)
    except httpx.HTTPError:
        return False
    return True


def populate(settings: Settings, reader: HttpEpitechClient, writer: Epitech, now: datetime) -> dict:
    """Remplit les deux bases autour de `now`. Renvoie le bilan (compteurs, vérification du journal, refus)."""
    initialize(settings)  # migrations (+ démo si SEED_DEMO=true) : terminaux 1 à 4
    with connect(settings.db_path) as connection:
        if connection.execute("SELECT 1 FROM seed_history WHERE name = ?", (MARKER,)).fetchone():
            raise SeedRefused("Base Famoco déjà remplie (fake-v1). Pour recommencer : docs/DONNEES_FICTIVES.md.")
        famocos = connection.execute("SELECT COUNT(*) FROM famocos").fetchone()[0]
        sessions = connection.execute("SELECT COUNT(*) FROM attendance_sessions").fetchone()[0]
    if famocos != 4 or sessions:
        raise SeedRefused("La base Famoco doit être neuve (4 terminaux de démo, aucun appel) : "
                          "voir docs/DONNEES_FICTIVES.md.")
    local, rng = zone(settings.alert_timezone), random.Random(2026)
    campus = fill_epitech(writer, rng, now.astimezone(local).date(), local)

    simulation = Simulation(settings, reader, now, rng)
    simulation.setup(campus["rooms"])
    exit_scan = {a["id"] for a in campus["activities"] if a["nom"] in EXIT_SCAN_COURSES}
    for activity in sorted(campus["activities"], key=lambda a: a["starts_at"]):
        simulation.plan_call(activity, activity["id"] in exit_scan)
    simulation.plan_campus_life(campus["activities"])
    print(f"Famoco : {len(simulation.events)} événements à rejouer (4 dernières semaines)…")
    refused = simulation.run()
    simulation.final_fleet_state()
    with connect(settings.db_path) as connection:
        connection.execute("INSERT INTO seed_history(name) VALUES (?)", (MARKER,))
        counts = {label: connection.execute(sql).fetchone()[0] for label, sql in (
            ("terminaux", "SELECT COUNT(*) FROM famocos"),
            ("appel(s) terminé(s)", "SELECT COUNT(*) FROM attendance_sessions WHERE status = 'closed'"),
            ("appel(s) en cours", "SELECT COUNT(*) FROM attendance_sessions WHERE status = 'open'"),
            ("présences", "SELECT COUNT(*) FROM attendance_records WHERE status = 'present'"),
            ("absences", "SELECT COUNT(*) FROM attendance_records WHERE status = 'absent'"),
            ("corrections", "SELECT COUNT(*) FROM attendance_corrections"),
            ("alertes d'absences", "SELECT COUNT(*) FROM absence_alerts"),
            ("récaps du parc", "SELECT COUNT(*) FROM fleet_reports"),
            ("événements d'audit", "SELECT COUNT(*) FROM audit_events"))}
    return {"counts": counts, "audit": simulation.audit.verify(), "refused": refused,
            "simulated_mails": simulation.mailer.sent}


def main():
    parser = argparse.ArgumentParser(description="Remplir les bases avec un jeu de données fictif réaliste")
    parser.add_argument("--famoco-url", default=os.getenv("FAMOCO_URL", "http://127.0.0.1:8000"),
                        help="Adresse du serveur Famoco, pour vérifier qu'il est arrêté")
    parser.add_argument("--force", action="store_true", help="Ne pas vérifier que le serveur Famoco est arrêté")
    args = parser.parse_args()
    logging.basicConfig(level=logging.ERROR, format="%(levelname)s %(name)s : %(message)s")

    settings = Settings.from_env()
    write_key = os.getenv("ADMIN_API_KEY", "").strip() or next(iter(settings.admin_api_keys), "")
    if not write_key:
        sys.exit("ADMIN_API_KEY (ou ADMIN_API_KEYS) manquante : clé d'écriture de l'EPITECH fictif. Charger .env.")
    if not settings.audit_key:
        print("Attention : AUDIT_KEY vide. Le journal sera vérifiable seulement par un serveur lui aussi sans AUDIT_KEY.")
    if not args.force and famoco_running(args.famoco_url.rstrip("/")):
        sys.exit(f"Un serveur répond sur {args.famoco_url} : arrêter Famoco pendant le remplissage (ses tâches de "
                 "fond fermeraient les appels en cours de création). Autre service sur ce port : --force.")
    reader = HttpEpitechClient(settings.epitech_api_url, settings.epitech_timeout, api_key=settings.epitech_api_key)
    try:
        reader.check()
    except DomainError as error:
        sys.exit(f"API EPITECH injoignable sur {settings.epitech_api_url} : {error.detail}")
    try:
        report = populate(settings, reader, Epitech(settings.epitech_api_url, write_key),
                          datetime.now(timezone.utc).replace(microsecond=0))
    except SeedRefused as error:
        sys.exit(str(error))
    finally:
        reader.close()
    if report["refused"]:
        print(f"Attention : {len(report['refused'])} action(s) refusée(s) par le service, par exemple :",
              *report["refused"][:5], sep="\n  ")
    print("Famoco : " + ", ".join(f"{value} {label}" for label, value in report["counts"].items()))
    audit = report["audit"]
    print(f"Journal d'audit : {'intact' if audit['valid'] else 'ALTÉRÉ'} ({audit['events']} événements, "
          f"{'signé HMAC' if audit['keyed'] else 'non signé'}). Aucun e-mail réel envoyé "
          f"({report['simulated_mails']} envois simulés).")


if __name__ == "__main__":
    main()
