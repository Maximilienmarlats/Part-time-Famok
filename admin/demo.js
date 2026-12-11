export const demoData = {
  "sessions": [],
  "rooms": [
    {
      "id": 1,
      "nom": "A101"
    },
    {
      "id": 2,
      "nom": "A102"
    },
    {
      "id": 3,
      "nom": "B201"
    }
  ],
  "students": [
    {
      "id": 1,
      "nom": "Alice Exemple",
      "student_card_id": "DEMO-CARD-001",
      "email": "alice.exemple@etudiants.example"
    },
    {
      "id": 2,
      "nom": "Noé Fictif",
      "student_card_id": "DEMO-CARD-002",
      "email": "noe.fictif@etudiants.example"
    },
    {
      "id": 3,
      "nom": "Lina Démo",
      "student_card_id": "DEMO-CARD-003",
      "email": "lina.demo@etudiants.example"
    },
    {
      "id": 4,
      "nom": "Sam Test",
      "student_card_id": "DEMO-CARD-004"
    }
  ],
  "activities": [
    {
      "id": 1,
      "nom": "Atelier Python fictif",
      "room_id": 1,
      "starts_at": "2026-10-05T09:00:00+04:00",
      "ends_at": "2026-10-05T11:00:00+04:00"
    },
    {
      "id": 2,
      "nom": "Projet Web fictif",
      "room_id": 1,
      "starts_at": "2026-10-05T11:00:00+04:00",
      "ends_at": "2026-10-05T12:00:00+04:00"
    },
    {
      "id": 3,
      "nom": "Réseau fictif",
      "room_id": 2,
      "starts_at": "2026-10-06T14:00:00+04:00",
      "ends_at": "2026-10-06T16:00:00+04:00"
    },
    {
      "id": 4,
      "nom": "Session de nuit fictive",
      "room_id": 3,
      "starts_at": "2026-10-05T23:30:00Z",
      "ends_at": "2026-10-06T01:00:00Z"
    }
  ],
  "registrations": [
    {
      "id": 1,
      "student_id": 1,
      "activity_id": 1
    },
    {
      "id": 2,
      "student_id": 2,
      "activity_id": 1
    },
    {
      "id": 3,
      "student_id": 1,
      "activity_id": 2
    },
    {
      "id": 4,
      "student_id": 3,
      "activity_id": 3
    },
    {
      "id": 5,
      "student_id": 4,
      "activity_id": 3
    },
    {
      "id": 6,
      "student_id": 2,
      "activity_id": 4
    }
  ],
  "famocos": [
    {
      "id": 1,
      "nom": "Famoco Saint-Denis 01 — fictif",
      "room_id": 1
    },
    {
      "id": 2,
      "nom": "Famoco Saint-Denis 02 — fictif",
      "room_id": 1
    },
    {
      "id": 3,
      "nom": "Famoco Saint-Denis 03 — fictif",
      "room_id": 2
    },
    {
      "id": 4,
      "nom": "Famoco Saint-Denis 04 — fictif",
      "room_id": 3
    }
  ]
};
