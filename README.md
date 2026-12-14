# Ballava: START HERE

*Cooks with you today. For you tomorrow.*

Ballava is a web app that runs in any browser and installs on a phone like a normal app. It:

- **plans the whole week** in one tap, with no repeated dishes, and lets you lock or swap meals
- **family vote on WhatsApp**: one link with the days and meals you choose; the family votes on one page, and the results show in the app
- **fasting days**: pick a day, a weekly fast or a festival, and the plan, swaps, votes, Cook screen and Chef recommend fasting (vrat) dishes
- **Sunday specials and special days**: biryani, puri bhaji, paneer and other special dishes for Sunday breakfast and lunch; add a date of birth, an anniversary, a puja at home or exam days in Family, and Ballava reminds you a week before and plans the day to suit (special dishes and a sweet, a puja without onion or garlic, lighter food in exam week)
- **how much to buy**: the shopping list says how much of each item the week's plan needs for your family ("Toor dal · about 500 g"), and Ballava notices when atta, rice, dal or other staples are **running low** from what you bought and what you've cooked since
- **order the shopping list from Blinkit, Zepto or BigBasket**: each item opens in the app, already searched, so you add it to the cart without typing (or share the list on WhatsApp, with amounts)
- **phone alerts**: one short message a day: "Paneer goes off tomorrow. How about Palak Paneer?", staples running low, special days a week ahead, rain or a hot day in your city, and on Sundays the week in one line, with buttons to **remove** gone-off food or **add** a low staple to the list without opening the app
- **grocery spending**: what the family spends on food each month, by kind, against a budget; **scan a bill** or an order screenshot (needs AI) and every item goes into your kitchen and the total into spending
- **seasonal and weather picks**: sarson ka saag and gajar halwa in winter, aam panna, buttermilk and curd rice in the heat, and pakodas with chai when it rains in your city; the plan, swaps and the Dashboard follow the season
- **weekly family report**: the last 7 days at the table in a few lines (leafy greens, protein, sweets, fried food and dishes that came round too often) with a tip for next week, ready to share on the family's WhatsApp group
- **the cook's menu, read aloud**: today's or tomorrow's menu in the cook's language (Hindi, Telugu, Tamil or English), on WhatsApp with a **🔊 tap-to-listen** link that reads it out on the cook's phone, or read out in the kitchen
- remembers what's in your kitchen and warns you before things spoil. Anything you type or photograph is kept, even items Ballava doesn't know yet (they're marked "your own"; recipes don't count them until an admin adds them)
- suggests dishes from what you already have (142 everyday recipes from every part of India)
- understands family needs: veg, Jain, no onion or garlic, diabetic, fasting, allergies, spice level, age and health goals
- **one meal, many plates**: tells you how to adjust one dish for each family member
- **food diary and dashboard**: logs what you made and spots what's missing, like greens or protein; ate out (a party, a restaurant)? Tap **🍽 Ate out?** in the calorie meter and add what you had in its small window, for breakfast, lunch, dinner or a snack, and the calories still add up
- tiffin planner, prep reminders, leftover ideas and fasting days
- guides you while cooking: big steps, timers, a **pressure-cooker whistle counter** that can **listen for the whistles** (on any step, even while you move on to the next one) and rings an alarm, with a notice if the app is in the background, when the count is reached, read-aloud, and **hands-free voice** that understands your own words: "go to step 3", "two and a half minute timer", "how much dal?", "when do the tomatoes go in?", "what flame?", "what was the last step?", in English, Hindi, Telugu or Tamil, and with AI any cooking question ("can I use ghee instead?")
- **Is it done?** (needs AI): point the camera at the pan and it says what it sees and what to do (keep frying, lower the heat, ready). "Keep checking" looks every 30 seconds and says when it's ready
- **Bachao!** mode rescues dishes (too salty, burnt, split kadhi…) and says honestly when food isn't safe
- **family accounts**: one shared kitchen, plan and list across phones, by family code. **Several people can stay signed in on one browser at once**, each in their own tab (like switching Google accounts), and each account's data stays separate on the device
- **real sign-in** with Supabase when you put it online: email codes, password reset and Google (see DEPLOY.md), and with a mobile number, codes by WhatsApp or SMS
- **Help & support**: anyone signed in can report a problem or ask a question (More, Help & support); admins answer it in the admin portal and the reply shows in the app
- **admin portal** at `/admin` for recipes, ingredients, Bachao fixes, announcements, festivals and support requests
- optional AI (needs an AI key): **Ballava Chef**, a chat for any recipe by name, calories and swaps, and **Recipe Studio**, which gets or invents a recipe and reads a photo of your fridge

**The app is written in Python (Django).** Only the phone screens are JavaScript (React), because browsers can only run JavaScript.

---

## 1. The tools, explained

| Tool | What it is | What it does in Ballava | Where |
|---|---|---|---|
| **Python** | The programming language | All the thinking: matching dishes, weekly plans, no-repeat rules, family diets, the dashboard, Chef's built-in answers | `kitchen/engine.py`, `kitchen/planner.py` |
| **Django** | Python's most popular web framework | The web server, the API the phone screens call, sign-in, the database layer and the **admin portal** | `config/`, `kitchen/` |
| **Django admin** | The admin portal that comes with Django | Lets admins add recipes, ingredients, fixes, announcements and festivals, and manage users | `/admin`, set up in `kitchen/admin.py` |
| **SQLite** | A database stored in one file | Keeps accounts and each family's data | `data/db.sqlite3` (**back this up**) |
| **pytest** | Python's test runner | Runs over 150 automatic checks | `kitchen/tests/` |
| **Playwright** | Remote control for a real browser | Opens Chrome and clicks through the whole app like a person | `kitchen/tests/test_e2e_*.py` |
| **google-genai** | Google's official Python library | Talks to Gemini for Ballava Chef and Recipe Studio when `AI_PROVIDER=gemini` | `kitchen/ai.py` |
| **anthropic** | Anthropic's official Python library | Talks to Claude for Ballava Chef and Recipe Studio when `AI_PROVIDER=claude` | `kitchen/ai.py` |
| **WhiteNoise** | A small Django add-on | Serves the phone app's files quickly | `config/settings.py` |
| **React** (JavaScript) | A library for building screens | Every button and screen on the phone. It asks Python whenever it needs thinking done | `src/` |
| **Node.js + esbuild** | JavaScript tools | Packs `src/` into `dist/`. **Only needed if you change the screens** | `build.mjs`, `package.json` |
| **Docker** *(optional)* | Packs the whole app into one "container" | Runs Ballava the same way on any computer or server, with one command | `Dockerfile`, `docker-compose.yml` |
| **gunicorn** | A production web server for Python | Runs Django inside Docker (and on live servers). Not used on Windows | `Dockerfile` |

**Do you need Docker?** No. On your own computer, plain Python (step 3) is simplest. Docker is handy for putting Ballava online, or for running it exactly the same way everywhere (step 6).

**Words you'll see:**
- **Terminal**: a window where you type commands. On Windows, use **PowerShell**.
- **Virtual environment (`.venv`)**: a private folder of Python libraries just for Ballava, so it doesn't clash with other projects.
- **localhost:8000**: "this computer, door number 8000". Only you can see it until you put the app online.
- **API**: the back door where the phone screens ask Django questions, like `/api/brain/plan`.
- **Migration**: Django's instructions for creating or updating database tables. `migrate` applies them.

---

## 2. Install Python (one time)

1. Go to **https://www.python.org/downloads/** and install Python **3.12 or newer**. On Windows, tick **"Add python.exe to PATH"**.
2. Open PowerShell and type `python --version`. You should see something like `Python 3.13.x`.

## 3. Run Ballava (without Docker)

Open PowerShell **inside the Ballava folder** (in File Explorer, click the address bar, type `powershell`, press Enter).

**First time only:**
```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py createsuperuser
```
- The first line creates the virtual environment, and the second installs Django and the other libraries into it.
- `migrate` creates the database in `data/db.sqlite3`.
- `createsuperuser` creates your **admin login**. Use your email as the username. It asks for the password twice and **hides what you type** (that's normal). Admin passwords need at least 12 characters.

**Every time:**
```
.venv\Scripts\python manage.py runserver
```
Then open **http://localhost:8000** (the app) or **http://localhost:8000/admin** (the admin portal). Press **Ctrl + C** in PowerShell to stop.

> **Tip:** you can "activate" the environment once with `.venv\Scripts\Activate.ps1`, and then just type `python manage.py runserver`. If PowerShell refuses with a "running scripts is disabled" error, keep using the full `.venv\Scripts\python` form shown above.

**Use it on your phone:** see [Use Ballava on your phone](#use-ballava-on-your-phone) below.

**First time in the app:** create an account (or tap **Continue without an account**), then tap **Try with a sample kitchen**.

**The sign-in page has three tabs:** **Sign in** and **Create account** (by email, or with a mobile number when codes by WhatsApp or SMS are set up) for families, and **Admin**, which signs admins straight into the admin portal. It is the only sign-in page: opening `/admin`, a wrong admin password and signing out of the admin portal all come back to it (on the Admin tab, or with "Continue as" for the people still signed in).

**Several accounts on one browser:** signing in to one account never signs out another. Each tab keeps its own account (a new tab starts with whoever signed in last). In the app, **More → Account → Accounts on this browser** switches account, adds another, or signs everyone out. An admin signed in to the portal and family accounts signed in to the app don't affect each other either. Signing out removes only that account's data from the device.

**The app opens on the Dashboard**, which greets you by name ("Good morning, Deepak"; guests can tell it their name) and shows today's menu, shortcuts, what to use up soon and your calories.

**The navigation bar:** **Dashboard** (the first screen: greeting, today, calories, every meal with its calories, and the food diary) · **Cook** (what to cook now) · **Plan** (the week) · **🧑‍🍳 Chef** (in the middle: your AI chef, on any screen) · **Kitchen** (what you have) · **List** (shopping) · **More** (saved dishes, family, Bachao, Recipe Studio, account).

**On a computer** the bar becomes a sidebar on the left, pages use the full width (dishes and plans in several columns, recipes with ingredients and steps beside the details), and on wide screens Chef opens as a panel docked on the right. **Ctrl+K** (⌘K on a Mac) opens and closes Chef, and **/** jumps to the box to type in (Kitchen, Shopping list). Tablets, and phones turned sideways, show two columns.

**Moving around** (`src/motion.js`): pages slide forward into a recipe and back out of it, and sideways between the tabs; going back returns you to the same place on the page, and a page you've already seen shows at once instead of "Thinking…". Taps ripple, the highlight glides to the tab you tap, panels slide up and can be pulled down to close (or closed with Esc), in cook mode you swipe across a step to go to the next one (or back), ticked items glide into place, photos fade in and charts draw themselves, and a thin bar along the top shows when Ballava is working something out. **Less movement** in Settings turns all of it off.

## 4. Admin logins and passwords

- **Create an admin:** `.venv\Scripts\python manage.py createsuperuser`
- **Forgot an admin password?** `.venv\Scripts\python manage.py changepassword you@example.com` (it asks for the new one twice, hidden). Old passwords can't be looked up, only replaced.
- **Change it while signed in:** in the admin portal, click **Change password** at the top right.
- **Stop someone signing in:** in the admin portal, open **Users**, untick **Active**, and save. They are signed out at once.

What the admin portal does:
- **Dashboard:** numbers at a glance, quick actions, recipes waiting for review, recent changes, and AI use for the last 7 days. The bar under the header jumps to every section.
- **📊 Usage** (on the Dashboard's quick actions): how Ballava is used, in numbers only. New accounts today, this week, this month and in all, with a bar for each of the last 8 weeks; people active today, this week and this month; how many families share their kitchen with more than one person; how many families use each part of the app (kitchen, plan, diary, shopping list, spending...); the app languages; phones with alerts on; the recipe-book dishes cooked most this month; and AI use. It never shows which family did what: every number is a count.
- **Recipe book:** *every* recipe in one list, including the 142 built-in ones that live in the code, with search, filters (meal, diet, built-in or added, live, hidden or draft) and calories per serving. Click a dish to see everything about it: ingredients with grams and calories for each line, steps, allergens, Jain and onion/garlic checks. From there, **Edit** (for a built-in dish this starts your own copy), **Hide from users**, or **Open in the app**.
- **Ingredients:** every ingredient with calories, protein, carbs, fat and fibre per 100 g, what a cup or piece weighs, and how many recipes use it. When you add an ingredient, fill in its nutrition so recipes count its calories.
- **New kitchen items added by the AI:** when the AI is on and a family types or photographs something that isn't in Ballava's ingredient list (say kohlrabi), the AI fills in its details (category, diet, allergens, other names, nutrition, how long it keeps, a few dishes made with it) and adds it to the list by itself, for every family. It's marked **Added by AI**: the Dashboard counts them, and **Ingredients** in the admin can filter them, so you can check the details and untick it. Something the AI isn't sure about stays the family's own item, as below. After adding, the family sees **🍳 Cook with it**: recipe-book dishes made with what they added, and for a new ingredient no recipe uses yet, the AI's dish ideas, each one tap from a full recipe.
- **New kitchen items:** when a family adds something to their kitchen that isn't in Ballava's ingredient list and the AI didn't add it (the AI is off or unsure), it's still kept in their kitchen, and you're told: **🥕 Ingredients** on the section bar shows a red count, the Dashboard lists it under **Needs your attention**, and the Ingredients page shows it at the top, with how many families added it. Click **➕ Add to Ballava**: the form is filled in with a first guess and the id the families' items already have. Check it, add the nutrition, and save. Their items then become that ingredient by themselves, and recipes count it. Something added under another name works too, if you put the family's word in **Other names**. **🆕 New kitchen items** lists them all; mark ones you don't need **Not needed**. Only families signed in to an account are counted (a guest's kitchen stays on their phone).
- **Adding a recipe:** click **➕ Add a recipe** and choose how to start: **✨ Write it for me** (AI fills in everything from the dish's name), **📋 Paste a recipe** (from WhatsApp, a website or your notes; works without AI too), **📖 Copy a recipe**, or type it yourself. Pick ingredients by any name (tamatar, pyaz, kandi pappu) or type a whole line like "2 cups toor dal"; write "for 5 minutes" or "3 whistles" in a step and the timer is added. Calories, diet, allergens and anything left to fix show beside the form as you type. If an ingredient isn't in the list, add it right there. Then press **🚀 Publish**, or **💾 Save draft** to finish later.
- **Changing a recipe:** open it in the Recipe book and click **Edit**. Users keep seeing the last published version until you publish again. Recipes that break the safety rules (for example "gluten-free" with atta, or meat without a food-safety note) can't be published. The owner (a superuser) publishes in one click; other admins press **Send to review**, and it's published after that.
- **Special dishes:** tick the **Special** tag on a recipe and the plan suggests it for Sunday breakfast and lunch and on family birthdays (and a little less on other days, so there are some left for Sunday). 19 built-in dishes have it, like Veg and Chicken Dum Biryani, Puri Bhaji, Masala Dosa, Paneer Butter Masala, Chole and Rice Kheer. A birthday sweet is a dish tagged **Sweet** that's eaten as a dessert.
- **Hidden recipes**, **Ingredients**, **Rescues** (Bachao fixes), **Announcements**, **Festivals**: changes reach users within a minute, even if they have the app open. A festival shows on the Plan tab, and on the Dashboard from 30 days before. Tick **Fasting day** and families get fasting dishes for it (they can say they don't keep it). A festival whose date has passed is not shown (the list says so).
- **Support requests:** problems and questions people send from the app (More, Help & support). **🙋 Support** on the section bar shows how many wait for a reply, and so does the Dashboard. Open one to read the conversation, write **Your reply**, and set the **Status** (Open, In progress, Resolved); replying moves an open request to In progress. The person sees the reply in the app, signed "Ballava team", with a red dot on More. If they write again on a resolved request, it opens again. The **Users** list shows who has requests open. Requests are private to the person (their family doesn't see them), go when their account is deleted, and are removed 6 months after they're resolved.
- **Audit log:** every change, with who made it and when.
- **Privacy:** admins see accounts only. Family kitchens, diets, health goals and meal diaries are never shown in the portal. Kitchen items Ballava doesn't know yet are shown by name, with how many families added them, never which.

After 5 wrong admin passwords, that login is locked for 15 minutes.

## 5. Test that everything works

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```
This runs **554 checks** in a few minutes: the recipe book has no typos, a vegetarian never sees chicken, a week has 21 different meals, families can't see each other's data, admins can't see family health details, wrong passwords get locked out, and much more. You should see `554 passed`. The tests never call a real AI or use your keys.

**Real-browser checks (about a minute):**
```
.venv\Scripts\python -m playwright install chromium
.venv\Scripts\python -m pytest -m e2e
```
This opens a hidden Chrome on a phone-sized screen and uses the whole app like a family would: sign up, plan the week, cook with the whistle counter, log meals, join a family on a second phone, edit offline, share the plan and vote from the WhatsApp link, see a festival an admin just added, fast for a day, get a birthday reminder and plan the birthday menu, add exam days and plan lighter meals, see how much to buy, send the cook the menu in Hindi and open its tap-to-listen link on the cook's phone, find the nearest city from the phone's location, where it's raining, and get pakodas and the week's report, paste, check and publish a recipe as an admin, send a support request that an admin answers, add a kitchen item Ballava doesn't know that an admin then adds, check the pan with a pretend camera, and count cooker whistles from a sound file (and ignore a tap, talking and a mixer). It also tries hands-free cooking with a pretend microphone, a fridge photo with a pretend AI, a real photo for a dish Chef's AI writes, planning a day with Chef, changing a planned meal, the settings (dark theme, colour, text size) and the computer layout, and how it moves: going back to the same place on a page, the tab highlight, pulling Chef down to close it, swiping between cooking steps, Ctrl+K and `/` on a computer, and "Less movement" turning the slides off. Screenshots go to `test-screenshots/`. You should see `93 passed`.

> The tests switch AI **off** on purpose (so they never use your key or your free limit). That's why the test screenshots say "AI is off"; your own app is not affected.

## 6. Run Ballava with Docker (optional)

1. Install **Docker Desktop** from https://www.docker.com/products/docker-desktop/ and start it.
2. In the Ballava folder:
   ```
   docker compose up --build
   ```
   The first build takes a few minutes. Then open **http://localhost:8000**.
3. Create your admin login (in a second PowerShell window):
   ```
   docker compose exec web python manage.py createsuperuser
   ```
4. Stop it with **Ctrl + C**, or `docker compose down`.

Your data lives in a Docker **volume** called `ballava-data`, so it survives restarts and rebuilds. `docker compose down -v` **deletes** it, so be careful with `-v`.

What the Docker setup does: it builds the phone screens with Node.js, installs Python and the libraries, then runs Django with **gunicorn** (a production web server) as a normal (non-root) user. It also updates the database tables each time it starts, and checks every 30 seconds that the app is healthy.

## 7. Change the app

- **Add or change a recipe:** use the admin portal, with no code at all. (The built-in ones are in `kitchen/data/recipes.py` and `recipes_more.py`; the format is explained at the top of the file.) Then run `pytest`. It tells you if a recipe has a typo or a wrong tag.
- **Add an ingredient or a local name:** `kitchen/data/ingredients.py`, as comma-separated other names. Give every new ingredient a row in `kitchen/data/nutrition.py` too (calories per 100 g and what a cup or piece weighs); a test checks that none are missing.
- **Add a Bachao fix:** `kitchen/data/rescue.py`.
- **Change a translation:** `kitchen/locales/hi.json`, `te.json` and `ta.json` (Hindi, Telugu, Tamil). Each line is `"English": "translation"`. Keep `{words in braces}` and `<b>…</b>` exactly as they are. Then run `pytest`, which checks every file, and `npm run build`. A new recipe, or a step an admin changes, shows in English until it has a line of its own.
- **Change how dishes are chosen:** `kitchen/engine.py` (matching) and `kitchen/planner.py` (weekly plans, no repeats, family goals, dashboard).
- **Change a screen or colours:** files in `src/` (colours are at the top of `src/styles.css`). This needs **Node.js** (https://nodejs.org, LTS). Once: `npm install`. Then `npm run build` (or `npm run dev` to rebuild every time you save). Refresh the browser to see changes.
- **Change the database tables:** edit `kitchen/models.py`, then run `python manage.py makemigrations` and `python manage.py migrate`.

## 8. Switch on AI (optional)

**What AI adds:**
- **Ballava Chef (🧑‍🍳 Chef, in the middle of the navigation bar on a phone, at the top of the sidebar on a computer):** a short chat window that knows your kitchen, your family's needs (without their names), recent meals, the plan, your saved dishes and the whole recipe book with calories. It also knows which screen and recipe you're on.
  - **Ask for any dish by name and you get exactly that dish.** "Chicken biryani" gives chicken biryani, never something else. If it's in the recipe book you get that recipe; if not, the AI writes it. Either way you see **what you're missing**, with **🛒 Add missing** for your shopping list. If it breaks a family rule (for example meat for a vegetarian), you still get it, with a clear warning.
  - Every answer's dishes come with **Open recipe**, **🛒 Add missing**, **📅 Tomorrow** (adds it to tomorrow's plan) and **♡ Save**, plus suggested follow-up questions.
  - **🕘 Your chats:** every conversation is saved. When you're signed in they're kept in your account (private to you, not shared with the family or shown to admins), so they survive signing out and follow you to your other phones and computers. Without an account they stay on that device. Open an old one to carry on (a new chat shows your recent ones), start a **＋ New chat**, or delete them.
  - 📷 **Photo of your fridge:** tap 📷, then **Take a photo** (a phone opens its camera; a computer with a webcam opens a live camera in the app) or **Choose a photo**. The AI names what it sees and the items go **straight into your kitchen**, with **Undo**. The same 📷 button is in the **Kitchen** tab, next to 🎤, and in Recipe Studio.
  - 🎤 listens, 🔊 reads answers aloud. The window shows which AI is connected, and checks again each time it opens.
- **Recipe Studio (More → Recipe Studio, or the button on the Cook screen):** name a dish for its exact recipe, or leave it empty to invent one from your kitchen for a chosen meal. Dishes already in the recipe book open straight away, with no AI needed.
- **Calories for food from outside:** on the Dashboard, the **🍽 Ate out?** button in the calorie meter opens a small window (like Chef's) that takes what the family had at a party or a restaurant ("Chicken biryani, raita, gulab jamun"), for breakfast, lunch, dinner or a snack, today or yesterday. The AI estimates each dish as it's made outside, all in one go; a dish that's in the recipe book is linked to it, and without AI it counts the recipe's calories. Today's menu then shows that meal as eaten out instead of still suggesting the planned dish. For a meal already logged without calories, **✨ Estimate** asks the AI (or type them yourself).
- **Ask in your own words:** Chef doesn't need set phrases. "My kids are begging for bhel puri tonight", "could you walk me through pav bhaji?" or "నాకు బేల్ పూరి చేయడం నేర్పించండి": the AI says which dish you mean, and you get exactly that dish (its recipe card if it's in the recipe book, otherwise a full new recipe, with a real photo).
- Every AI answer is checked before you see it: only real recipes are linked, and the AI never *suggests* a new dish that breaks a family rule (diet, Jain, allergies, diabetes). A dish you ask for by name always comes, with a clear warning if it breaks one. Diet and allergens of AI recipes are worked out from the ingredients, not just from what the AI claims, and calories are counted by Ballava when it knows the ingredients.

**Without AI** (or when the free limit is used up), Chef still answers simple questions on its own: any recipe-book dish by name with what you're missing, what to cook, tiffin ideas, the plan, calories of any recipe-book dish or ingredient, protein-rich or light ideas, and fixes for common mistakes. It finds the dish in most ways of asking, in English, Hindi, Telugu or Tamil ("I'd love to try making bhel puri for the kids", "बच्चों के लिए भेल पूरी बनाना सिखाओ", "குழந்தைகளுக்காக பேல் பூரி செய்யுங்க"), and knows "make me happy" or "how long to cook rice" aren't dishes. Chat that isn't about one dish needs the AI. A dish that isn't in the recipe book (say chicken biryani) is never swapped for one that only shares a word with it: Chef says it isn't in the book, names a plainer version if the book has one (Dosa for masala dosa), and the full recipe comes when the AI is back.

**The Dashboard tab** (works with or without AI):
- **Today:** a ring showing calories against your daily goal (default 1,800 kcal per person; tap to change), plus protein, carbs and fat, and the calories of today's and tomorrow's plan. **🍽 Ate out?** next to it adds food from a party or a restaurant.
- **Over 7, 14 or 30 days:** average calories and protein a day, and a calories-per-day chart with your goal line.
- **One breakdown card with three tabs:** where calories come from (protein, carbs, fat), the average for each meal, and the dishes adding the most, with **a lighter swap** that suits your family.
- **Every meal you logged, by name, with its calories:** the latest 6, and **Show all** for the rest. Then a WhatsApp summary.
- Everything is laid out to need little scrolling: side by side on a computer or tablet, compact on a phone.
- The **Food diary** is the second view on the same tab.
- Calories are one serving of each logged meal: a rough guide per person, not medical advice.

AI can use either of two providers. You choose with one line in `.env`, and can switch any time:

| `AI_PROVIDER=` | AI | Cost | Key setting | Get a key |
|---|---|---|---|---|
| `claude` (default) | Anthropic Claude | Paid (a few rupees per recipe) | `ANTHROPIC_API_KEY` | https://platform.claude.com (add billing, then **API Keys**) |
| `gemini` | Google Gemini | **Free tier** (daily limits) | `GEMINI_API_KEY` | https://aistudio.google.com/apikey (sign in with a Google account, click **Create API key**) |

1. If you don't have a `.env` file yet, copy `.env.example` to a new file named `.env` in the Ballava folder.
2. In `.env`, set `AI_PROVIDER=claude` (or `gemini`) and paste the key after the matching `..._API_KEY=`. Save.
3. Restart the server (Docker: `docker compose up -d --force-recreate`). In the app, tap **🧑‍🍳 Chef** and ask for any recipe, or open **More → Recipe Studio**.

To switch later, change `AI_PROVIDER` and restart. You can keep both keys in `.env`; only the chosen one is used. To pick a different model, set `ANTHROPIC_MODEL` or `GEMINI_MODEL`. With Claude, the default `claude-haiku-5-5` is fast and the cheapest; `claude-sonnet-5-5` and `claude-opus-5-5` (the best answers) cost more. Quick jobs (hands-free answers, the camera check, fridge photos) ask Claude to think less, so they come back fast.

Good to know:
- **Free tier and privacy:** on Gemini's free tier, Google may use what Ballava sends (kitchen items, and family diet needs like allergies or diabetes) to improve its products. Before real families use your online app, switch to `claude`, or to Gemini's paid tier.
- **Free limits:** when the day's free Gemini limit is used up, Chef says so and the rest of the app keeps working.
- Keep keys secret: never share `.env` or put keys in the code. Keys stay on the server and browsers never see them.
- Each family can make at most 10 AI requests per minute (`AI_RATE_LIMIT`).
- Both AIs get the same safety rules, and their answers go through the same checks. With Claude, if the AI declines a request for safety reasons, Anthropic automatically retries it on a suitable fallback model.

**Planning with Chef:** say **"Plan my day"**, **"Plan tomorrow with a light dinner"** or **"Plan my week"**. Chef makes a real plan with the same rules as the Plan tab (no repeats, everyone's diet, what's in your kitchen, your locked meals kept), adjusts it to what you asked for, and shows it as a card with every meal and the day's calories. Tap **📅 Add to my plan** and it's in the Plan tab. Works without AI too.

**Changing one planned meal:** in the Plan tab, tap **⇄** next to a meal. You get 6 ideas, each with why it fits, its calories and anything you'd need to buy. **🔁 Show other ideas** never shows the same dishes again, **✨ Just pick for me** chooses the best one, or search any recipe by name. Your choice is locked, so "Refresh unlocked meals" keeps it.

**Chef or Recipe Studio?** Both use the same AI. **Chef** is a conversation: ask anything, follow up, get several ideas, plan and shop from the answers. **Recipe Studio** (More → Recipe Studio) is the one-tap form: type a dish (or nothing), pick a meal, and get one full recipe card, plus the fridge-photo scanner.

**Hands-free cooking** (in cook mode, Chrome or Edge): tick **🎤 Hands-free** and just talk to Chef while you cook, in your own words. Said briefly, the everyday things happen at once on the phone ("next", "go back", "timer 5 minutes", "whistle", "stop"). Anything else that sounds meant for Chef goes to the server, which answers from the recipe or, with the AI on, follows the whole conversation: questions ("how much dal?", "and how much of it?"), several things at once ("next, and start a timer"), and what you just tell it ("the onions are golden", "I burnt the masala", "I don't have curd"). Chef also offers what a step needs: a timer for a step with a time, listening for the cooker's whistles, the next step when a timer ends; a plain **"yes"**, **"haan"**, **"సరే"** or **"சரி"** (or "no") answers it. Every new step is read aloud, the conversation shows under the step (what wasn't for Chef fades), and it ignores its own voice reading the steps. The microphone works on `localhost` and on `https` sites; on a plain `http://192.168…` address, phones block it.

## Settings (More → ⚙️ Settings)

Saved in your account, so they follow you to every device:
- **Look:** theme (match my phone, light or dark), colour (saffron, curry leaf, peacock, brinjal, turmeric, chilli), text size (normal, large, extra large), less movement, a light buzz on taps (Android phones), and show or hide calories.
- **Starting the app:** open on the Dashboard, Cook, Plan or Kitchen; menu language.
- **Cooking:** read steps aloud and hands-free cooking on by default, voice speed (with a "Hear it" button).
- **Phone alerts:** turn on the daily alert for this phone (see **Phone alerts** below).
- **Food and health:** vegetarian dishes only, Sunday specials, daily calorie goal, and a link to family diets and allergies.
- **Season and weather:** seasonal picks on or off, and your city for rain and hot days (pick it, or tap **📍 Use my location**; see **Seasonal and weather picks** below).
- **Chef:** short, normal or detailed answers; reply in English, Hindi, Telugu or Tamil (or the language you write in); delete all chats.
- **Your data:** the 6-month rule, and download or delete your data. **Reset settings** puts everything back.

## Hindi, Telugu and Tamil

Pick a language in **More** (or Settings). The whole app changes:
- menus, buttons, messages and errors from the server;
- every recipe-book dish: its name, ingredients, amounts, steps and safety notes;
- Bachao fixes, festivals, day and month names;
- the steps read aloud in cook mode, the hands-free answers and the camera check;
- **hands-free cooking listens in that language**: say "अगला", "5 मिनट का टाइमर", "దశ 3", "టైమర్ ఆపు", "அடுத்து", "ஐந்து நிமிட டைமர்", or ask "दाल कितनी डालूं?", "తరువాత ఏమిటి?", "உப்பு எவ்வளவு போடணும்?". English words still work too ("next", "timer"), however the phone writes them. Say "help" in your language (मदद, సహాయం, உதவி) to hear what Chef can do. The words live in `src/handsfree.js` (what the phone does at once, and yes or no) and `kitchen/cooking.py` (questions answered from the recipe, and what the AI is told).

Chef already answers in the language you choose under Settings → Chef, and understands a dish asked for in Hindi, Telugu or Tamil ("भेल पूरी कैसे बनाएं", "పెసరట్టు ఎలా చేయాలి", "பொங்கல் எப்படி செய்வது").

**Reading aloud in more languages.** Cook mode can read the steps aloud in English, Hindi, Telugu, Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Odia or Urdu, whatever language the app is in: pick it under **Read aloud in**, in cook mode or Settings → Cooking. Recipe-book dishes in Hindi, Telugu and Tamil use the app's own words (no AI needed). Anything else (an AI recipe, or the other languages) is translated once by the AI when you start cooking, and kept on the phone (`/api/cook/steps`). Hands-free answers and the camera check speak that language too. The phone needs a voice for the language: if it has none, Cook mode says so (add one in the phone's settings under Text-to-speech). Hands-free still listens in English, Hindi, Telugu or Tamil.

Two things stay in English for now:
- **Dishes the AI writes** in Recipe Studio stay in English.
- **New recipes and edited steps** show in English until they are translated (see "Change a translation" above).

You can type kitchen items in Hindi, Telugu or Tamil, like "टमाटर, प्याज़", "ఉల్లిపాయ, టమాటా" or "வெங்காயம், தக்காளி".

**Before you publish:** the translations were written by AI. Ask a native speaker of each language to read through them, especially the recipe steps and safety notes.

**More languages: Kannada, Malayalam, Marathi, Bengali and Gujarati.** The app is ready for them; each needs its words file, written once by the AI with your AI key:
1. `.venv\Scripts\python manage.py translate_app kn` (or `ml`, `mr`, `bn`, `gu`). It says how many texts there are (about 2,800: every word the app shows, every built-in recipe and every ingredient name) and how many AI requests that takes (about 50), and asks before it starts, since it uses your AI key.
2. It works in batches of 60 and checks each answer: the `{placeholders}` and **bold** must stay, and the words must be in the language's own script. Anything that fails is asked again. Progress is saved after every batch (`kitchen/locales/kn.json.partial`), so if it stops, run it again and it carries on.
3. When every text is done it writes `kitchen/locales/kn.json`. Run `npm run build` (or `node build.mjs`), then deploy: the language appears in **More → Language** by itself, with its own script, dates and hands-free voice.
4. Ask someone who speaks it to read through the app before you tell people.

Later, after adding words to the app: put them in `hi.json`, `te.json` and `ta.json` as before, then run `translate_app kn --missing` for each added language, which translates only the new words. `pytest kitchen/tests/test_i18n.py` checks that every language file has the same words.

## Dish photos

Every recipe-book dish shows a **real photo**, so anyone can see what it looks like before they cook it. You see them on the dish cards, on each recipe's page, in Chef's answers and in the family vote.

- **Where they come from:** Wikimedia Commons and Flickr (found through [Openverse](https://openverse.org)). The photographers share them under free licences (Creative Commons or public domain) that allow use in apps, on condition that they are named. Photos under "non-commercial" or "no changes" licences were left out.
- **Credits:** each recipe's page names the photographer and the licence under the photo. **/photo-credits** lists them all, and the privacy page links to it.
- **The files:** `public/dishes/` holds the photos (a large 1200 × 900 and a small 480 × 360 WebP of each), and `kitchen/data/dish_photos.json` holds who took each one, the licence and where it came from. To change a built-in photo, replace both files and update its entry, with a new `v` so phones fetch the new picture. `pytest kitchen/tests/test_photos.py` checks that every dish has both files and a credit with a free licence.
- **No AI pictures:** none of the photos are AI-made, and the admin portal no longer makes them.
- **Close matches:** no free photo exists of three dishes, so they show the nearest real dish: **Leftover Roti Upma** shows kothu parotta, **Samak Rice Khichdi** a home-style khichdi, and **Samak Pulao** a matar pulao. A photo of your own (below) is the best fix.
- **Offline:** a phone keeps each photo once it has shown it. A photo it hasn't seen yet shows a plain bowl outline until it's back online.

**Your own photo:** in the admin portal, open **Recipe book → a dish → 📷 Photo**. Upload a JPEG, PNG or WebP, at least 600 pixels wide and at most 15 MB. It replaces the built-in photo, and the app shows it within a minute. Ballava saves a large and a small version in the database, so they survive restarts on Render too. **Remove your photo** brings the built-in one back. Only upload photos you took, or have the right to use.

**Other dishes get a real photo too.** A dish that isn't in the recipe book (one Chef's AI or Recipe Studio writes, like bhel puri or pav bhaji, or one an admin added without a photo) shows a real photo of that dish, found by its name:
- **How:** the server looks the dish up once on Wikimedia Commons, then Openverse (Flickr). It takes only freely licensed photos (Creative Commons BY or BY-SA, CC0, public domain) whose title names every word of the dish, so a chicken biryani never gets a chicken curry. Photos of the dish being made, of a packet, a stall or a menu are skipped. If nothing is close enough, the dish shows a plain bowl outline rather than a wrong photo (and it's looked up again a week later).
- **Kept and credited:** the photo is resized like an uploaded one and kept in the database, so the phone only ever loads it from your own server. The recipe page names the photographer and licence under it, and **/photo-credits** lists every photo found this way.
- **Privacy:** only the dish's name is sent to Wikimedia Commons and Openverse, never anything about the family. The privacy page says so. To switch it off, set `DISH_PHOTO_SEARCH=0` in `.env`.
- **Limits:** one phone can look up 12 new dishes a minute; dishes already looked up don't count. If Wikimedia asks Ballava to slow down, it waits at least two minutes and uses Openverse meanwhile.

## Home page, terms of use and privacy policy

- **/about** is Ballava's public home page: what it does, in a page anyone can open without signing in. Share it with friends, and give it to Google (Branding: *Application home page*) and the Play Store as the app's website. With `PLAY_STORE_URL` set, it has a **Get it on Google Play** button.
- **/terms** is the terms of use: who can use Ballava, that its food, health and allergy advice is a helper and not medical advice, that AI answers can be wrong, and what isn't allowed. It names the AI in use, like the privacy policy.
- Both are linked from the sign-in screen, **More** and **Account**, and every public page links to the others at the bottom.

Ballava has a privacy page at **/privacy**. It is linked from the sign-in screen, the agree box, **More** and **Account**. It follows how your server is set up: which AI, which sign-in services and how long data is kept. In `.env`, set `SITE_OWNER` (you, or your company) and `PRIVACY_CONTACT` (an email for data requests). Without them, the page names no one and sends people to **More → Help & support** in the app.

Have a lawyer read it, and the terms, before the app is used by people outside your family. India's DPDP Act applies to health details like diets and allergies.

**Updating from an older version:** photo uploads need a new library (Pillow), and uploaded and found photos need two new tables.
- **Without Docker:** run `.venv\Scripts\pip install -r requirements.txt`, then `.venv\Scripts\python manage.py migrate`.
- **Docker and Render:** both happen on their own when you rebuild (`docker compose up --build`) or deploy.

## Use Ballava on your phone

**A. On the same Wi-Fi (quickest).** Your computer's Wi-Fi address is `192.168.29.192` (find it with `ipconfig`: "Wi-Fi", "IPv4 Address").
1. Start Ballava on the computer: `docker compose up -d` (or `.venv\Scripts\python manage.py runserver 0.0.0.0:8000` when Docker is off).
2. Connect your phone to the **same Wi-Fi** as the computer.
3. On the phone, open Chrome and go to **http://192.168.29.192:8000**. Sign in with the same account as on the computer, and everything is there.
4. If it stops working one day, your router may have given the computer a new address. Check `ipconfig`, put the new address in `.env` on the `DJANGO_ALLOWED_HOSTS=` line, and run `docker compose up -d --force-recreate`.

Everything works this way, including 📷 photos (the phone's camera opens). Two things need **https**, which this address isn't: 🎤 voice (hands-free cooking, speaking items) and "Add to Home screen". For those, use B.

**B. With a free https link (everything works, even on mobile data).**
1. Once: `winget install --id Cloudflare.cloudflared`
2. With Ballava running: `cloudflared tunnel --url http://localhost:8000`
3. It prints an address like `https://something-random.trycloudflare.com`. Open it on your phone, then Chrome menu → **Add to Home screen** to install Ballava like an app.
4. Press **Ctrl + C** to stop it. The address changes each time. While it runs, anyone with the address can reach your sign-in page, so share it only with family. (`.env` already allows these addresses.)

**C. Always on, for the whole family:** put it online (step 10) and you get a permanent https address.

## Family vote on WhatsApp

1. In **Plan**, tap **Share on WhatsApp and vote** under a day, or **Share the week on WhatsApp and vote** at the top. You need to be signed in.
2. Choose the days and meals, and add a note if you like. Each meal gets your planned dish and two more ideas that suit the whole family.
3. Tap **Make one link**, then **Send on WhatsApp**, and pick your family group.

The message is short, with **one link that has everything you chose**. It opens a page with every meal, day by day, with calories and cooking time; tapping a dish is the vote. Nobody needs an account or the app, and they can add their name and change their mind. Votes appear in **Plan** and on the **Dashboard** within about 10 seconds. **Use the winners** puts the winning dishes in the plan and locks them; a tie keeps the dish you planned. A vote closes at the end of the day of the meal.

Two things to know:

- **This is Ballava's own vote, not WhatsApp's poll feature.** WhatsApp's share links can only fill in a message, so a website can't create a WhatsApp poll or read its result.
- **The links must open on your family's phones.** Links made on `localhost` use your Wi-Fi address instead, and those open only for people on your Wi-Fi. For family elsewhere, open Ballava from an https address (see above) and share from there, or put that address in `.env` as `PUBLIC_URL`. If the address changes, older links stop opening.

Anyone who has the link can vote and see the votes and names, so share it only with your family.

## Fasting days

There are three ways to fast, and all of them change what Ballava recommends for that day:

- **A day you pick:** tap **🪔 Fasting?** on a day in Plan, or on Today's menu, and choose everyone or only some people. (**Fasting today** in Family is the same, and ends by itself tomorrow.)
- **Every week:** in More → Family, under "Fasts every week on".
- **A festival an admin marked as a fasting day:** it's kept automatically. Untick **We keep this fast** if your family doesn't. Small children, and people marked pregnant or diabetic, keep their usual meals unless you choose them.

When everyone fasts, breakfast, lunch and dinner are fasting (vrat) dishes; when some do, they get their own three dishes and the others eat as usual. Swapping a meal, the family vote, the Cook screen, groceries, the cook's menu, Recipe Studio and Chef all follow. If a day is already planned, choosing to fast changes that day only, and calling the fast off brings the usual meals back. When a fasting festival is added after you planned, the day shows **Plan fasting meals**, so nothing you planned is replaced without asking.

The 24 fasting dishes use no grains, dals, onion or garlic (sabudana, samak, kuttu, rajgira, makhana, potato, fruit, milk and so on). Families keep fasts differently, so skip what yours avoids. Fasting isn't right for everyone: check with a doctor if you're pregnant, diabetic or on medicine.

## Ordering the shopping list online

In **List**, under **🛒 Order online**, pick the app you use: **Blinkit**, **Zepto** or **BigBasket** (Ballava remembers it). Each item then has a **Blinkit ↗** button: it opens Blinkit (the app if it's on the phone, its website otherwise) with that item already searched. Add it to your cart there, come back, and tap the next one; items you've opened get a ✓. When the order arrives, tick the items and tap **I bought the ticked items** to move them into your kitchen.

Why not fill the cart in one go? None of these apps lets another app put things in your cart, so Ballava does the next best thing: no typing, one tap per item. The search addresses live in `src/shops.js`; if a store changes its website, fix it there. (Swiggy Instamart does let approved partners build a cart, through its MCP service at mcp.swiggy.com; that needs an application to Swiggy.) Only the item's name goes to the store, and only when you tap.

## How much to buy, and what's running low

- **Amounts on the shopping list:** each item says how much this week's plan needs, for the people in your family, in a size shops sell: "Toor dal · about 500 g · for Dal Tadka and Sambar", "Spinach · about 2 bunches", "Eggs · about 12 pcs". A lunchbox counts as one child's portion, a fasting meal as the people fasting. The amounts also go into the WhatsApp list ("- Toor dal (500 g)") and show on the Plan's groceries. Items you added by hand that no planned dish needs have no amount. The sums come from the recipes' own quantities (`kitchen/groceries.py`), so they say "about".
- **Running low:** when you tick bought items, Ballava remembers how much you bought. For staples that keep (atta, rice, dals, besan, spices, sugar, ghee...), it counts what the meals since then used (your food diary, or the plan when a meal wasn't logged) and what the coming week's plan needs. Anything that won't last the week shows in a **📉 Running low** card on the Dashboard, with **+ List** (adds it with an amount: what you bought last time, or two weeks of the plan) and **Still have enough** (if Ballava is wrong, it counts from today). The Kitchen shows "about 400 g left" next to each staple. Items with no amount count as a usual pack (5 kg of atta or rice, 1 kg of a dal, 100 g of a spice). Perishables (milk, paneer, vegetables) have use-by days instead.
- **Use these soon:** the Dashboard's ⏳ card suggests a dish for each item about to go off: one already in today's or tomorrow's plan, or the best dish your kitchen can make with it ("Try Palak Paneer →").

## Grocery spending

**More → 💰 Grocery spending** shows what the family spent on food this month, and how that compares with last month.
- **Adding to it:** scan a bill (below), type the amount when you tick off the shopping list (**Spent on these**, optional), or add an amount by hand with what it was for and its kind (groceries, vegetables & fruit, milk & dairy, meat & fish, other).
- **What you see:** the month's total, a bar for each kind (**Where it went**), and every entry with where it came from; ‹ and › go to other months. Remove an entry with ✕.
- **A monthly budget**, if you set one: a bar shows how much is used. The daily phone alert says once when the month reaches 90% of it, and once if it goes over ("💸 Groceries this month: ₹11,200 of your ₹12,000 budget.").
- **Shared with the family**, like the shopping list: everyone in it sees the same totals and can add. Without an account it's kept on the phone.
- Entries are deleted 6 months after their date, like diary meals. Nothing about spending goes to the AI.

## Scan a grocery bill

In **My kitchen** (and in **Grocery spending**), **🧾 Scan a bill** reads a shop bill or an order screenshot from Blinkit, Zepto, BigBasket or any other app, and adds everything at once.
1. Take a photo of the bill, or pick a screenshot or saved photo.
2. The AI reads the shop's name, the date, each item with its quantity and price, and the total. Ballava matches each item to its own ingredients (so "Amul Taaza 500ml" becomes Milk, 500 ml), and leaves out lines that aren't food (soap, bags, delivery fees), saying how many.
3. You check the list: untick anything that shouldn't go in, and correct the total if it's wrong.
4. **Add to kitchen and spending**: the items go into **My kitchen** with how much was bought (so "running low" counts from there), and the total goes into this month's spending.

The photo is sent to the AI to read, then thrown away; the privacy policy says so. It needs the AI switched on. Items Ballava doesn't know become the family's own items, as when typed, and the admin portal hears about them.

## Phone alerts

One short message a day on the phone, in the app's language, from 9 in the morning (the family's own time): food that goes off today or tomorrow with a dish to use it in ("⏳ Paneer goes off tomorrow. How about Palak Paneer?"), food that has gone off and is still in the kitchen ("⚠️ Curd has gone off. Check it, and take it out of My kitchen.", said once, and again a month later if it's still there), staples running low (each one at most once a week), birthdays, anniversaries, a puja or exam days a week ahead and on the day, rain or a hot day in your city with a dish for it ("🌧️ Rain today. How about Onion Pakoda with chai?"), and on Sundays the week in one line ("🥗 This week: leafy greens on 3 of 7 days, protein on 6"). No alert when there's nothing to say. Turn it on in **Settings → 🔔 Phone alerts** (signed-in accounts; on an iPhone, add Ballava to the Home Screen first and open it from there).

Setting it up (once, for whoever runs Ballava):
1. Make the key: `.venv\Scripts\python manage.py vapid_keys`, and put the `VAPID_PRIVATE_KEY=...` line it prints in `.env` (on Render: Environment). Keep it secret and keep it; a new key means everyone turns alerts on again.
2. Set `VAPID_SUBJECT=mailto:you@your-domain.com` (how browser push services can reach you if something goes wrong). `REMINDER_HOUR` changes the 9 o'clock.
3. That's it: the alerts go out when anyone opens the app after that hour, or when the uptime monitor from DEPLOY.md ("Keep it awake") checks `/api/health`. Without such a monitor, free hosting that sleeps when nobody visits needs a wake-up: set `CRON_SECRET` to a long random word, and have a free scheduler (cron-job.org, for example) open `https://your-site/api/cron/reminders` every 30 minutes with the header `X-Cron-Secret: <that word>`. Or run `python manage.py send_reminders` from any scheduler (`--now` sends today's alert straight away, for a test).

**Buttons on the alert.** When the alert mentions food that has gone off, it has a **Remove from kitchen** button; for staples running low, **Add to shopping list** (with how much to buy). Tap it and it's done without opening the app, and the phone says so ("Taken out of My kitchen: Curd."). If someone in the family already did it, or bought the item again since, nothing changes ("Already out of My kitchen."). Each button works for 3 days, only for the person the alert was sent to, and only while they're still in that family: the alert carries a signed note of what to do (signed with the server's secret key, so nobody can make one up). Android phones show the buttons; an iPhone shows the alert without them, and tapping it opens the app as before.

How it works: the browser gives Ballava a private address at its push service (Google's for Chrome, Mozilla's for Firefox, Apple's for an iPhone). Each message is encrypted for that one phone (`kitchen/push.py`, the Web Push standard), so the push service passes it on without being able to read it. The words are worked out on the server from your saved data (`kitchen/reminders.py`); nothing goes to the AI. Signing out stops the alerts for that account on that phone.

## Sunday specials and special days

- **Sundays:** the plan puts special dishes at Sunday breakfast and lunch: masala dosa, puri bhaji or aloo paratha in the morning, and biryani, chole, rajma or a paneer curry for lunch (and chicken or mutton curry for families who eat meat). Dinner after the big lunch is an ordinary one. The day shows **✨ Sunday special**, and swapping a Sunday meal offers special dishes first. Don't want it? Settings → Food and health → **Sunday specials**.
- **Birthdays:** in More → Family, add a **Date of birth** (it's optional). From a week before, the Dashboard and Plan show a **🎂 birthday card** ("Asha's birthday, Sat 12 Dec, in 7 days · Asha turns 9"), and the app says it once when you open it. Tap **Plan the birthday menu**: that day gets special dishes at every meal, what the birthday person loves, and a sweet (rice kheer, sooji halwa...) shown as **🎂 Sweet** in the plan. Meals you locked stay. Nobody diabetic gets a sweet pushed on them; on a fasting day the meals stay fasting dishes and the sweet is a fasting one. Someone born on 29 February has their birthday on the 28th in other years.
- **The family's own days:** in More → Family → **🎉 Special days**, add an **anniversary** (every year), a **puja at home** (once or every year; without onion or garlic that day unless you untick it, and with a sweet for prasad), or **exam days** (from the first to the last day, for the children who have them). They get the same reminder card a week before. An anniversary or puja gets special dishes and a sweet; exam days get lighter meals (protein, greens, nothing deep-fried, not too heavy) and a light lunchbox for the children with exams.
- **Privacy:** dates of birth and special days are only used for the reminders and the menu. They're never sent to the AI (Chef sees "Person 1: vegetarian", not names, birthdays or special days).

## Seasonal and weather picks

- **The season:** Ballava knows India's seasons: winter (December to February), summer (March to May), the monsoon (June to September) and the mild months after it. In winter the plan leans to warming food (sarson ka saag with makki roti, bajra and jowar rotis, methi dal, gajar halwa), in summer to cooling food (curd rice, buttermilk, aam panna, raita), and in the monsoon to hot, comforting food (rasam, khichdi, pakodas). It's a nudge, not a rule: your family's diets, likes and the no-repeats rule still come first. Dishes made from one season's produce (sarson ka saag, gajar halwa, aam panna, mango lassi) hardly come up out of season. The plan, swaps, the family vote and Chef's plans all follow, and a dish picked for the season says why ("Warming for winter").
- **On the Dashboard:** a **🌦️ card** shows a few dishes for today ("❄️ Winter warmers", "☀️ Summer coolers", "🌦️ Monsoon favourites", or with your city's weather "🌧️ Rain today: something hot and crisp"), each with its reason. With a city picked, the card is there every day with today's weather ("🌤️ Today's weather · ☁️ Hyderabad: 21–29°C"), even when the day calls for nothing special.
- **Your city's weather:** in **Settings → 🌦️ Season and weather**, pick your city (45 Indian cities), or tap **📍 Use my location**. Then the week's forecast counts too, and it wins over the month: a **rainy day** (4 mm of rain or more, or a likely shower) brings pakodas and hot soups, a **hot day** (35 °C or more) coolers and light food, and a **cold day** (22 °C or less by day, or 12 °C or less at night) warming food. An ordinary day still counts as its season when the weather agrees: winter where mornings are 18 °C or cooler (Delhi, Hyderabad, Bengaluru), summer where afternoons reach 32 °C. Chennai's warm December nights don't, so Chennai gets no winter food. Each day on the Plan shows its weather ("🌧️ Rain likely · 19–24°C"), and on a rainy or hot day, a dish for it on top of the plan ("🌧️ Rainy evening? Onion Pakoda with chai →"). The phone alert mentions it in the morning.
- **📍 Use my location:** the phone (GPS, or Wi-Fi on a laptop) says where it is, and the phone itself works out the nearest city on the list, which is saved as if you'd picked it. Your exact position is never sent anywhere, not even to Ballava's server. Within 60 km it says "Found you near Chennai"; further away it names the nearest city and the distance; more than 300 km from every city (abroad, say) it leaves the choice to you, since that city's weather would be wrong. Browsers ask your permission first, and only allow this on `https` sites and `localhost`, so the button doesn't show on a plain `http://192.168…` address.
- **Abroad:** families whose phones keep another part of the world's time don't get India's seasons, since theirs differ. They still get the weather of a city they pick.
- **Switch it off:** Settings → Season and weather → **Seasonal picks**.
- **Where the weather comes from:** a phone knows where it is, but not whether it will rain, so a forecast service is still needed: [MET Norway](https://api.met.no) (the Norwegian Meteorological Institute), free and with no key or account. Ballava's server asks it for the chosen city's forecast, sending only the city's position on the map (never anything about the family), and keeps the answer for 3 hours, so all the families in one city share one lookup. MET gives hourly forecasts for the first days and 6-hourly ones after that; `kitchen/weather.py` turns them into India's calendar days (high, low, rain, and the day's most notable weather). If MET is slow or down, there's simply no weather that day and the season still counts. The app shows "Weather data from MET Norway" wherever the weather appears, as its licence (CC BY 4.0) asks.
- **Why MET Norway and not Open-Meteo:** Open-Meteo's free service counts lookups per internet address, and cloud hosts like Render send many customers' sites out through the same few addresses. Once other sites use up the day's allowance, Open-Meteo refuses everyone on that address ("HTTP Error 429: Too Many Requests" in the logs). MET counts each app, by the name it gives, and allows businesses too.
- **For whoever runs Ballava:** it works with no setting. MET's terms ask every request to say which app it is and how to reach whoever runs it, so Ballava sends "Ballava/1.0" with your site's address (`PUBLIC_URL`, which Render fills in). To give an email instead, set `WEATHER_CONTACT=you@your-domain.com`. Without either (on your own computer, say), there's no weather and the log says why. To use Open-Meteo instead (a paid plan, for example), set `WEATHER_URL=https://customer-api.open-meteo.com/v1/forecast?apikey=YOUR_KEY`; the app reads either service. `WEATHER_URL=off` turns the weather off; the seasons still work. If the weather is missing, Render's **Logs** show a line starting "Weather for" with the reason.

## Weekly family report

The Dashboard shows **🥗 Your family's week**: the last 7 days at the table, in a few lines.
- **Leafy greens, vegetables, protein, whole grains and fruit:** on how many of the 7 days the family had them, with a little bar for each. Greens on fewer than 4 days, or vegetables or protein on fewer than 5, are marked.
- **Sweets and fried food** (how many meals), and dishes that came round **three times or more** ("🔁 Aloo Paratha: 3 times").
- **A tip or two for next week**, with a dish your family can have ("Add leafy greens on 3 more days next week, like Methi Pappu or Everyday Dal Palak."). A balanced week says so.
- **Share on WhatsApp** sends it to the family group in a few lines; **Plan next week** goes to the Plan.
- **Where the numbers come from:** the food diary, and for days already gone, planned meals nobody logged (so families who plan but rarely log still get a fair picture; the card says how many were planned but not logged). It counts one serving per dish, in food groups: a friendly nudge, not a medical report. It needs about 5 meals before it shows. Nothing goes to the AI (`kitchen/report.py`).
- On Sundays, the phone alert has the week in one line.

## The cook's menu, read aloud

For families with a house cook. On the **Plan**, **👩‍🍳 Send the menu to your cook** writes today's or tomorrow's menu (breakfast, lunch, dinner, the lunchboxes, the sweet on a special day, and notes on each person's plate) **in the cook's language**: pick Hindi, Telugu, Tamil or English in the card, whatever language you use the app in; Ballava remembers it. Dish names come in that script too ("पालक पनीर").
- **🔊 Listen** reads it out on your phone, for a cook standing in the kitchen.
- **Share on WhatsApp** sends it, with a **🔊 tap-to-listen link** at the end. The cook taps it and their phone reads the menu aloud, in their language, line by line (**🔊 Listen**, with a **Slower** tick box), and shows it in big letters. No app, account or sign-in is needed, and many cooks would rather listen than read.
- **Privacy:** the menu travels inside the link itself, after the `#`, a part browsers never send to any server. So nothing is stored and nothing about the family goes anywhere to make it work. The phone's own voice does the reading (a phone without a voice for that language says how to add one, under Text-to-speech in its settings, and the menu is on screen anyway). Untick **Add a 🔊 tap-to-listen link** to send the text alone.

## Your data: kept in your account, for 6 months

- **Everything you do is saved in your account:** kitchen, family, plan, shopping list, food diary, saved (❤️) dishes, AI recipes, your calorie goal and name, and your chats with Chef. Sign out and in again, or use another phone or computer, and it's all there. (Signing out clears the phone itself, because phones get shared.)
- **After 6 months it goes:** each diary meal, grocery spending entry, saved dish, AI recipe (unless still saved) and chat is deleted 6 months after its date, and a family account nobody has used for 6 months is deleted with its data. Your kitchen, family and plan stay while you use Ballava. Admin accounts are never removed.
- This happens **by itself once a day**. To run it now: `.venv\Scripts\python manage.py cleanup_old_data` (Docker: `docker compose exec web python manage.py cleanup_old_data`). Change the period with `DATA_RETENTION_DAYS` in `.env` (`0` keeps everything). The admin dashboard shows the last clean-up.

## Error reports

When something breaks, you hear about it instead of waiting for a family to complain.
- **Where:** every error, on the server and in the app's screens on people's phones, is written to the server's log (Render: your service → **Logs**; search "Error"). Errors on phones reach the server through `/api/report-error` (at most 5 per visit, each reported once).
- **With Sentry (free, recommended):** make a project at [sentry.io](https://sentry.io) (platform *Django*), copy its **DSN**, and set `SENTRY_DSN` in `.env` (on Render: Environment). Sentry then groups the errors (the same error on 100 phones is one issue), emails you when a new one appears, and shows which version of the app had it. The privacy policy then names Sentry, and where it keeps the reports (Germany or the United States, from the region you chose when you made the Sentry account).
- **What a report holds:** what went wrong, the code where it happened, the page's address without anything after `?`, the app's screen by name only ("recipe"), the app's version and the browser. **Never:** who it was, cookies, what they typed or sent, what was asked of the AI or its answer, or the values inside the code. `kitchen/errors.py` strips them before anything leaves the server.

## Backups

Supabase's free plan keeps no backups, so Ballava makes its own: every Sunday at 03:00 (India), GitHub copies the whole database into a locked file and keeps it for 90 days.
- **Set up once:** in GitHub, the repository → **Settings → Secrets and variables → Actions → New repository secret**: `DATABASE_URL` (the same as in Render) and `BACKUP_PASSPHRASE` (20 characters or more; keep a copy in your password manager, because without it the backups can't be opened by anyone, you included). Then **Actions → Weekly backup → Run workflow** once, to see it work.
- **Getting one:** **Actions → Weekly backup →** a run → **Artifacts**. The file is `ballava-<date>.backup`.
- **Why locked:** anyone can download what GitHub keeps for a public repository. The file is encrypted with your passphrase (scrypt and AES-256-GCM, `kitchen/backup.py`), so without it the file is noise. It's also checked: each backup is opened again before it's saved.
- **Restoring:** `.venv\Scripts\python manage.py restore_backup ballava-2026-12-14.backup` asks for the passphrase and writes `ballava-2026-12-14.json`. Point `DATABASE_URL` at a **new, empty** database, run `migrate`, then `import_data ballava-2026-12-14.json`. Delete the `.json` afterwards: it holds families' private data.
- **By hand, anytime:** `backup_data --out my.backup` (with `DATABASE_URL` and `BACKUP_PASSPHRASE` set) makes the same file on your computer.
- GitHub pauses scheduled jobs in a repository with no changes for 60 days. It emails you first; one click on **Enable workflow** turns it back on.

## 9. Sign-in codes by WhatsApp and SMS

Once codes by WhatsApp (Meta's WhatsApp Cloud API) or SMS (Twilio) are set up, the sign-in page has two tabs, **✉️ Email** and **📱 Mobile number**:
- **Mobile number:** type the number, pick **💬 WhatsApp** or **📱 SMS**, and type the 6-digit code. A new number makes an account; a known one signs in. Didn't get it? **Send again**, or **Send by SMS instead** (or on WhatsApp).
- **Email, without the password:** **Sign in with a code instead**, then **✉️ Email**, **💬 WhatsApp** or **📱 SMS**. WhatsApp and SMS codes go to the mobile number saved on the account, shown partly hidden ("+91 ••••• ••210").
- **Saving a number:** right after making an account with an email, Ballava asks **Add your mobile number?** (or **Skip for now**). Anytime later: **More → Account → 📱 Mobile number** to add, change or remove it. A number is saved only after its own code is typed, and one number belongs to one account.
- **A new email account still confirms its address by email once.** A code on the phone proves the phone is yours, not the email address; otherwise anyone could open an account in someone else's email.
- On Android, Chrome fills in an SMS code by itself.
- **To try it on your computer:** add `OTP_DEV_MODE=1` to `.env`, and each code appears on screen instead of being sent. This is ignored on a live site.
- **For real:** DEPLOY.md, step 9. Each way switches on once its keys are set; codes go only to Indian (+91) numbers unless you change `PHONE_COUNTRY_CODES`.

## 10. Put it online

**[DEPLOY.md](DEPLOY.md)** has every step: Supabase (sign-in and database), Render (hosting), your own domain, emails and Google sign-in, all on free plans except the domain. Nothing changes on your own computer until you fill in those settings.

## 11. Project map

```
ballava/
├── README.md              ← this guide
├── manage.py              ← Django's command line (runserver, migrate, createsuperuser…)
├── requirements.txt       ← Python libraries the app needs
├── requirements-dev.txt   ← extra libraries for testing
├── .env.example           ← settings template (copy to .env)
├── Dockerfile, docker-compose.yml, .dockerignore   ← Docker set-up (optional)
├── config/                ← Django settings and web addresses
│   ├── settings.py
│   └── urls.py            ← /admin, /api/…, and the app itself
├── kitchen/               ← the Ballava Django app (all Python)
│   ├── data/              ← recipes, ingredients (with Hindi/Telugu/Tamil names), nutrition per 100 g, Bachao fixes
│   ├── locales/           ← the app in Hindi, Telugu and Tamil, and any language translate_app adds (used by the server and the phone screens)
│   ├── i18n.py            ← picks the words for each request's language
│   ├── pages.py, photos.py ← the home page, terms, privacy and photo-credits pages; dish photos (built-in ones, and ones admins upload)
│   ├── errors.py          ← error reports: the server's log, and Sentry when SENTRY_DSN is set, with private details stripped
│   ├── backup.py          ← locking and opening backups (management commands: backup_data, restore_backup)
│   ├── management/commands/ ← manage.py commands: backups, export and import, translate_app, clean-up, alerts
│   ├── webphotos.py       ← real photos for dishes that aren't in the recipe book, found by name (DISH_PHOTO_SEARCH)
│   ├── templates/, static/ ← the admin portal's look, dashboard, recipe book and ingredient pages, the privacy page
│   ├── engine.py          ← understanding what people type, matching dishes, family rules
│   ├── planner.py         ← weekly plans, no repeats, goals, plates, tiffins, Sunday specials, birthdays and special days, the cook's menu, dashboard, Chef's built-in answers (when AI is off)
│   ├── groceries.py       ← how much to buy for the plan, what's running low, and a dish for food about to go off
│   ├── push.py, reminders.py ← phone alerts: Web Push encryption and signing, the daily alert and its buttons
│   ├── seasons.py, weather.py ← seasonal and weather picks: what each day calls for, and the city's forecast (MET Norway, or Open-Meteo)
│   ├── report.py          ← the weekly family report: greens, protein, sweets, fried food and repeats
│   ├── nutrition.py       ← calories: turns "1/2 cup", "2 cloves" into grams, then kcal per serving
│   ├── assistant.py       ← what Ballava Chef is told about the family, and the checks on its answers
│   ├── api.py, urls.py    ← the API the phone screens call
│   ├── models.py          ← database tables
│   ├── admin.py           ← the admin portal
│   ├── ai.py              ← Ballava Chef and Recipe Studio (Gemini or Claude, chosen by AI_PROVIDER)
│   ├── security.py        ← rate limits and phone codes
│   └── tests/             ← pytest checks and real-browser tests
├── src/                   ← the phone screens (React, JavaScript); screens/Listen.jsx is the cook's tap-to-listen page; motion.js the slides, ripples and pull-down panels
├── public/                ← page skeleton, icons, offline support, and dishes/ (the built-in dish photos)
├── dist/                  ← the built screens Django serves (made by `npm run build`)
├── .github/workflows/     ← the weekly backup (GitHub Actions)
├── data/                  ← the database and secret key (created when you run it; back it up)
└── legacy_js/             ← the old JavaScript server, kept for reference (safe to delete)
```

## 12. Troubleshooting

| Problem | Fix |
|---|---|
| `python` is "not recognised" | Reinstall Python with **Add python.exe to PATH** ticked, then close and reopen PowerShell. |
| "Error: That port is already in use" | Ballava is already running in another window. Close it, or use another port: `runserver 8001`. |
| "No module named django" | You're not using the virtual environment. Use `.venv\Scripts\python …`, or run the install step again. |
| "no such table" | Run `.venv\Scripts\python manage.py migrate`. |
| The page says "Loading recipes…" forever | The server isn't running, or the phone can't reach it. Start `runserver` and refresh. |
| Typing ingredients doesn't work offline | Reading typed words happens on the server. Offline, pick items from the list instead. |
| Forgot the admin password | `.venv\Scripts\python manage.py changepassword you@example.com` |
| Chef says "AI is off", or Recipe Studio says it needs AI | First reload the page (or tap **Check again**): the app may have opened while the server was restarting. If it still says so, check `.env` has `AI_PROVIDER=gemini` with `GEMINI_API_KEY=...` (or `claude` with `ANTHROPIC_API_KEY=...`), then restart the server. |
| Chef says "free AI limit is used up" | Gemini's free daily limit is reached. Wait (it resets daily), or switch to `AI_PROVIDER=claude`. |
| Page looks old after an update | Refresh hard: **Ctrl + Shift + R**. |
| "no such column" after an update | Run `.venv\Scripts\python manage.py migrate` (Docker does this by itself when it starts). |

---

**Safety notes built into Ballava:** cooked rice and meat warnings on the risky dishes, steaming sprouts, a "when in doubt, throw it out" rescue entry, raw sprouts hidden in pregnancy, and AI recipes always come with food-safety rules. Allergy matching and health goals are helpers, not guarantees or medical advice. Always read packaged food labels and follow your doctor.
