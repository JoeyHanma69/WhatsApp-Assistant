# WhatsApp Assistant: two businesses, one server

One Flask webhook and two agents. Which agent answers depends on the WhatsApp number the message came in on.

- agents/itinerary: Southern Compass Itineraries (made up). It checks clients against their booking (ref plus full name), tells them what's next, takes confirmations, sends reminders and escalates when someone is running late. The rule: miss a booked item and it's gone.
- agents/freelance: Linao Tec. It greets people, answers FAQs and books a free 30-min discovery call (name, service, date, time). It checks hours and clashes.

Both agents send alerts to your own WhatsApp (OWNER_WA_ID) for new bookings, escalations and change requests.

## Run it locally

    python -m venv venv
    source venv/bin/activate            # Windows: venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env                # Windows: copy .env.example .env
    python -m pytest tests -q           # 88 tests
    python chat_cli.py freelance        # chat in the terminal
    python chat_cli.py itinerary --phone 61400000101   # seeded client: SCI1001 / Mia Thompson

## Go live on WhatsApp

1. Meta developer app, add WhatsApp. Add a number for each business, or just one number (set DEFAULT_AGENT; customers switch with #itinerary or #freelance).
2. Put the phone number IDs, tokens, app secret and OWNER_WA_ID in .env, and set DRY_RUN=false.
3. Run `python app.py` and expose it with `ngrok http 5000`.
4. Set the webhook URL to https://<ngrok>/webhook, use your WHATSAPP_VERIFY_TOKEN, and subscribe to "messages".
5. Reminders: add a cron job every 5 min:
       */5 * * * * cd /path/to/whatsapp-assistant && venv/bin/python -m agents.itinerary.reminders
   Outside the 24h window WhatsApp only allows templates, so get one approved and set ITINERARY_REMINDER_TEMPLATE.

## Edit the business details

- Itinerary facts, hold windows and urgent line: agents/itinerary/facts.py. Sample clients: agents/itinerary/data.py
- Freelance services, hours and FAQs: agents/freelance/config.py. Any line containing "TBC" stays hidden until you fill it in.
- AI replies are off by default. Set USE_AI_REPLIES=true and choose ollama or anthropic. The bot only answers from the facts files.

## Endpoints

    GET  /webhook          Meta verification
    POST /webhook          inbound messages
    POST /test/<agent>     {"wa_id": "...", "text": "..."}, then the reply
    GET  /alerts           recent owner alerts
