# Panel administracyjny – KP Szydłów RP

Webowy panel do zarządzania botem policyjnym Discord (Szydłów RP).

## Konta startowe

| Login          | Hasło                   | Rola         |
|----------------|-------------------------|--------------|
| `komendant`    | `Willerscheid1!`        | Komendant    |
| `podkomendant` | `AdministracyjnyPanel04`| Podkomendant |

## Co już działa

- Logowanie (login + hasło)
- Dashboard ze statystykami
- Lista funkcjonariuszy + wyszukiwanie + szczegóły (karta, plusy/minusy, historia kadr)
- Podania (filtr PENDING / ACCEPTED / REJECTED)
- Mandaty + wyszukiwanie
- Blacklista
- Status naborów
- Strona „Panele Discord” (przygotowana pod wysyłanie)

## Co będzie w kolejnych iteracjach

- Akcje z przycisków: awans, degradacja, plus/minus, zawieszanie odznaki, nadawanie odznaki
- Akceptacja/odrzucanie podań z panelu
- Wysyłanie paneli Discord na kanały (wymaga `DISCORD_TOKEN`)
- Otwieranie/zamykanie naborów
- Wspólna baza Postgres z botem (Neon free)

## Uruchomienie lokalne

```bash
cd panel
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# uzupełnij SECRET_KEY (opcjonalnie DISCORD_TOKEN)
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Wejdź na http://localhost:8000

## Hosting za free (Render / Railway)

1. Załóż darmowe konto na [Neon.tech](https://neon.tech) → utwórz projekt Postgres → skopiuj connection string.
2. W botcie na WispBytes zmień `DB_PATH` / połączenie na Postgres (asyncpg) – **to osobny krok migracji**.
3. Panel:
   - Render.com → New Web Service → połącz repo / wrzuć kod
   - Build: `pip install -r requirements.txt`
   - Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`
   - Env vars: `DATABASE_URL`, `SECRET_KEY`, `DISCORD_TOKEN`, `GUILD_ID`…

## Ważne: wspólna baza z botem

Bot obecnie używa **SQLite lokalnego** na WispBytes.  
Panel na osobnym hoście **nie widzi** tego pliku.

Żeby dane były wspólne na żywo:
1. Migracja bota na **Postgres (Neon free)**
2. Panel też łączy się do tego samego `DATABASE_URL`

Do tego czasu panel ma **własną lokalną bazę** (pusta na start) – służy do testu UI i auth.  
Po migracji na wspólny Postgres wszystko się zsynchronizuje.
