from common.repository import Repository


class EpitechRepository(Repository):
    tables = frozenset({"rooms", "students", "activities", "registrations"})

    def rooms(self, limit, offset):
        return self.all("SELECT * FROM rooms ORDER BY id LIMIT ? OFFSET ?", (limit, offset))

    def students(self, card, limit, offset):
        if card is not None:
            return self.all("SELECT * FROM students WHERE student_card_id = ? ORDER BY id LIMIT ? OFFSET ?", (card, limit, offset))
        return self.all("SELECT * FROM students ORDER BY id LIMIT ? OFFSET ?", (limit, offset))

    def activities(self, room_id, lower, upper, at, limit, offset):
        conditions, values = [], []
        if room_id is not None:
            conditions.append("room_id = ?")
            values.append(room_id)
        if lower is not None:
            conditions.append("ends_at > ? AND starts_at < ?")
            values.extend((lower, upper))
        if at is not None:
            conditions.append("starts_at <= ? AND ends_at > ?")
            values.extend((at, at))
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        return self.all("SELECT * FROM activities" + where + " ORDER BY starts_at, id LIMIT ? OFFSET ?", (*values, limit, offset))

    # Inscription + étudiant + activité + salle en UNE requête (auparavant 3 lectures de plus par ligne : ~0,5 s pour
    # 2 000 inscriptions, relues par l'admin toutes les 30 s). Les clés étrangères garantissent les jointures.
    REGISTRATIONS_SQL = (
        "SELECT r.id, r.student_id, r.activity_id, s.nom AS student_nom, s.student_card_id, s.email AS student_email, "
        "a.nom AS activity_nom, a.room_id, a.starts_at, a.ends_at, a.responsable_email, m.nom AS room_nom "
        "FROM registrations r JOIN students s ON s.id = r.student_id JOIN activities a ON a.id = r.activity_id "
        "JOIN rooms m ON m.id = a.room_id")

    def registrations(self, student_id, card, activity_id, limit, offset):
        conditions, values = [], []
        for column, value in (("r.student_id", student_id), ("s.student_card_id", card), ("r.activity_id", activity_id)):
            if value is not None:
                conditions.append(f"{column} = ?")
                values.append(value)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        return self.all(self.REGISTRATIONS_SQL + where + " ORDER BY r.id LIMIT ? OFFSET ?", (*values, limit, offset))

    def registration(self, identifier):
        return self.one(self.REGISTRATIONS_SQL + " WHERE r.id = ?", (identifier,))
