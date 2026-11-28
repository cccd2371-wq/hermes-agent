# Discord HQ: serwer z agentami

Prywatny serwer Discord, na którym działa Hermes (ten fork) jako bot, a n8n, GitHub i skrypty z workstation piszą przez webhooki. Hermes ma już wbudowaną obsługę Discorda (`hermes gateway`), więc nie ma tu osobnego bota: jest układ kanałów, skrypt, który go zakłada, i konfiguracja.

## Kanały

| Kategoria | Kanał | Kto pisze | Zachowanie Hermesa |
|---|---|---|---|
| 🏠 Start | `#start` | Ty | odpowiada tylko na @wzmiankę |
| 🤖 Agenci | `#hermes` | Ty ↔ Hermes | odpowiada na wszystko, bez @ |
| | `#zadania` | Ty ↔ Hermes | bez @; `//` na początku = notatka do `inbox/` |
| | `#coach` | Ty ↔ Hermes | bez @; ładuje skill `omarchy-hq-mentor` |
| | `#research` | Ty ↔ Hermes | na @wzmiankę, każde pytanie w osobnym wątku |
| 📣 Powiadomienia | `#cron` | Hermes | kanał domowy: tu trafiają wyniki cronów |
| | `#n8n` | webhook `hq-n8n` | ignoruje |
| | `#github` | webhook `hq-github` | ignoruje |
| | `#alerty` | webhook `hq-alerty` | ignoruje |

Układ jest w [`layout.json`](layout.json): zmień nazwy, prompty albo dodaj kanał i uruchom skrypt jeszcze raz. Skrypt tylko dokłada brakujące rzeczy, niczego nie usuwa.

Spraw biznesowych (marketing-biznes) tu nie ma: osobne i firmowe zostają rozdzielone. Jeśli kiedyś będą potrzebne, to na osobnym serwerze z osobnym botem.

## Co musisz zrobić (ok. 15 minut)

### 1. Aplikacja i bot w Discord Developer Portal

1. Wejdź na https://discord.com/developers/applications → **New Application** → nazwa `Hermes` → Create.
2. Zakładka **Bot**:
   - **Reset Token** → skopiuj token (pokazuje się raz). Nikomu go nie wysyłaj, nie wklejaj do czatu ani do repo.
   - Włącz **Message Content Intent** i **Server Members Intent**.
   - Wyłącz **Public Bot**, żeby nikt inny nie mógł go dodać.
3. Zakładka **General Information** → skopiuj **Application ID**.

### 2. Zaproś bota na serwer

Otwórz ten link, podmieniając `APP_ID` na Application ID, i wybierz swój serwer:

```
https://discord.com/oauth2/authorize?client_id=APP_ID&scope=bot+applications.commands&permissions=309777779792&integration_type=0
```

To uprawnienia z instrukcji Hermesa plus **Manage Channels** i **Manage Webhooks**, potrzebne skryptowi do założenia kanałów. Po założeniu możesz je botowi odebrać (Ustawienia serwera → Role → Hermes).

### 3. Podłącz Hermesa

Na workstation, w katalogu Hermesa:

```bash
hermes gateway setup        # wybierz Discord, wklej token
```

Kreator sprawdza token, mówi, czy intent jest włączony, i dopisuje Cię do `DISCORD_ALLOWED_USERS`. Tylko osoby z tej listy mogą rozmawiać z Hermesem, nawet jeśli ktoś inny wejdzie na serwer z zaproszenia.

### 4. Załóż kanały

Włącz w Discordzie Ustawienia → Zaawansowane → **Tryb dewelopera**, potem PPM na ikonę serwera → **Kopiuj ID serwera**.

```bash
cd deploy/discord-hq
python3 setup_server.py --guild ID_SERWERA --dry-run   # podgląd, nic nie zmienia
python3 setup_server.py --guild ID_SERWERA
```

Skrypt bierze token z `~/.hermes/.env` i zapisuje w `~/.hermes/`:

- `discord-hq.config.yaml` — blok `discord:` z ID kanałów; wklej go do `~/.hermes/config.yaml` (jeśli masz już sekcję `discord:`, połącz je),
- `discord-hq.env` — dopisz jego linie do `~/.hermes/.env`,
- `discord-webhooks.env` (uprawnienia 600) — adresy webhooków dla n8n, GitHuba i skryptów. Adres webhooka działa jak hasło: kto go zna, może pisać na kanał.

### 5. Uruchom

```bash
hermes gateway              # albo restart usługi, jeśli działa w tle
```

Napisz coś na `#hermes`. Powinny pojawić się reakcje 👀 i ✅ oraz odpowiedź.

Skill `#coach` zadziała po zainstalowaniu `omarchy-hq-mentor` do `~/.hermes/skills` (z omarchy-hq, `files/hermes/skills/`). Do tego czasu kanał działa jak zwykły czat z promptem coacha.

## Powiadomienia

**GitHub** — w każdym repo: Settings → Webhooks → Add webhook. Payload URL to `DISCORD_WEBHOOK_GITHUB` z dopiskiem `/github` na końcu, Content type `application/json`, zdarzenia: Pull requests, Workflow runs, Pushes.

**n8n** — węzeł Discord (tryb Webhook) albo HTTP Request `POST` na `DISCORD_WEBHOOK_N8N` z JSON-em `{"content": "tekst"}`. VM z n8n jest po pierwszym starcie offline, więc żeby to działało, trzeba jej pozwolić na ruch tylko do `discord.com` albo wysyłać przez hosta; to decyzja do podjęcia osobno.

**Skrypty i alerty** z workstation:

```bash
source ~/.hermes/discord-webhooks.env
curl -sS -H 'Content-Type: application/json' -d '{"content":"backup vaultu: OK"}' "$DISCORD_WEBHOOK_ALERTY"
```

## Prywatność

Discord to usługa w chmurze: wszystko, co trafia na serwer, wychodzi z maszyny. Nie wysyłaj tam notatek `private` ani niczego z lokalnej listy bezpieczeństwa. Prompt `#zadania` mówi Hermesowi, żeby nie czytał notatek `private`, jeśli nie działa na lokalnym modelu.
