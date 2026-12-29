# lead-finder-site-builder

Most prospecting tools stop at a list of businesses. This one carries a single
business all the way to a finished website and a written message you can send.

## What problem this solves

Plenty of small local businesses have no website at all, or one that was built
years ago and no longer works on a phone. They are good customers for anyone who
builds websites, but finding them takes hours of walking around a city, looking
things up, and writing notes.

This tool does that part for you. You type what you are looking for and where,
for example `bakery Novi Sad`, and it returns a ranked list of businesses,
putting the ones that need a website most at the top. From there it will check
what they already have, gather photographs you are legally allowed to use, write
a full instruction for the website, and draft the message you send the owner.

You still make every real decision. The tool prepares the work.

## The six steps

```
find  ->  rank  ->  check the old site  ->  gather photos  ->  build  ->  write
```

**1. Find.** You search for a trade and a place. The tool asks either Google or
OpenStreetMap and brings back local businesses, including the one thing that
matters most: whether they have a website.

**2. Rank.** Every business gets a score. No website is worth 50 points. A
website that exists but is in bad shape is worth 30. A rating of 4.3 or more
adds 20. Fifty or more reviews add 20, twenty or more add 10, and fewer than ten
take 30 away. Having a phone number adds 10.

The idea behind those numbers: a business with 200 reviews and a 4.6 rating that
has no website is clearly doing well but is invisible online, and that is the
ideal person to approach. A business with six reviews is either brand new or on
its way out, and is not worth your afternoon.

Every one of those numbers lives in `config.yaml` and you can change them
without touching any code.

**3. Check the old site.** For every business that already has a website, the
tool opens it and scores it from 0 to 100. It looks at whether the site opens at
all, whether it has a security certificate, whether it adapts to a phone screen,
how long it takes to load, how many years since it was last touched, what it was
built with, and whether it has the basics that search engines need.

Each problem it finds comes back as a plain sentence you can put straight into a
message, for example "the site does not adapt to phones, and around 70% of
people look you up on a phone".

A bad site scores lower than 60, which adds 30 points to that business and moves
it up your list. So the ranking covers both people who have nothing and people
who have something broken.

"Does not open" means the address does not exist, nothing answers, or the
server answers with an error page. Many sites, chains above all, turn away
automated visitors on purpose, with a 403 or a dropped connection, while they
open fine in a browser. The check names itself honestly and does not try to
get past that, so such a site stays unscored and is never called broken or put
in a message as one, and the autopilot leaves it alone.

**Busy map servers.** The OpenStreetMap servers are free and often full. When
all of them turn a search away, it waits `overpass.retry_wait_seconds` and
tries them again, `overpass.retry_rounds` times in all. An autopilot run does
not give up after that either: it waits a minute and runs the same search
again, then two minutes, then four, up to ten between tries, for as long as
the servers or the place lookup stay busy, and its page says so. Only **Stop**
ends that. A search that fails for another reason, such as a city the map does
not know, is skipped as before.

**4. Gather photographs.** Once the tool knows the trade, for example a pizzeria
or a dentist, it already knows what to look for. `config.yaml` holds a ready set
of searches for each trade, split by where the photographs belong on the page:
the image at the top, the gallery, section backgrounds, the interior.

Those searches go to Pexels, whose photographs are free to use commercially, so
they can go straight onto a demo site. Every folder gets a `sources.json` naming
the photographer and linking the original.

Nothing has to be described and no account is needed beyond the Pexels key. If
you do want the images closer to one particular place, you can add a few search
words such as "exposed brick industrial", which run as one more search, after
the ready ones, for the image at the top and the interior. A whole sentence is
refused, because it
matches pictures by stray words and loses the trade. Skipping that is the
normal case.

The searches for each spot on the page take turns: the first photograph comes
from the first search, the second from the second, and round again. Every search
lands in the set, and one that brings back the wrong kind of place costs one
photograph instead of all of them.

Stock is the floor, not the ceiling. A business with no website still has a
Google Maps listing and usually an Instagram page, so you can save a few of
their own photographs into a folder and hand it over as well. Those are sorted
by what is in them, mapped to where they belong on the page, and they take that
place from the stock ones: their storefront becomes the image at the top and
the stock one is dropped, while stock keeps the backgrounds nobody photographs
for themselves. A logo among them also sets the palette.

**5. Build.** It writes a folder, on your Desktop unless you point it somewhere
else, containing everything the website needs: the business details, the visual
direction, the list of sections, search keywords for that trade and city, the
photographs, and a complete instruction for building the site. Then the site
gets built into that folder.

**6. Write.** It drafts three versions of the outreach message, one for email,
a shorter one for Viber or WhatsApp, and a very short one for an Instagram
message. It records who you contacted and reminds you who has not answered after
four days.

It does not send anything. See "Things it will not do" below.

There are two ways through those six steps, and both stay available. By hand,
you pick each business from the table and answer a few questions about it
before its site is built. With the
[autopilot](#autopilot-one-city-start-to-finish), you type a city or let it
pick one, and it runs every step on its own with answers you set once, until
all that is left is reading the message and sending it.

## Requirements

Python 3.9 or newer. Nothing else. There is no database to install, no server
to configure, and no account you must have before you can try it.

Python 3.9 is what macOS still ships, and it works with one cosmetic cost:
`requests` prints a `urllib3 ... LibreSSL` warning above every command. The
warning is harmless, and it disappears if you install a current Python from
python.org or Homebrew and build the `venv` with that one instead.

## Installing it

Open a terminal and run these four commands, on macOS and Linux:

```bash
git clone https://github.com/andrijaivankovic/lead-finder-site-builder.git
cd lead-finder-site-builder
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt
```

On Windows the first two are the same and the last two differ, because the
launcher there is called `python` and the private copy lands in a different
folder. These two work in both Command Prompt and PowerShell:

```
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

### What `venv` is, and why every command starts with it

Python programs rely on libraries, which are pieces of code other people wrote
and shared. This project uses six of them.

Installing libraries the ordinary way puts them in one shared pile for your whole
computer. That works until two projects need different versions of the same
library, at which point one of them breaks and the reason is not obvious. It also
does not stay still: libraries change on purpose, and code written against one
version can stop running on the next. The problem rarely bites today. It bites a
year from now, when you come back to a project that used to work.

The third command, `python3 -m venv venv`, creates a folder called `venv` inside
this project holding its own private copy of Python and its own libraries.
Nothing outside that folder is touched, and nothing outside it can break what is
inside. Together with `requirements.txt`, which lists the exact libraries this
project needs, it is what makes the project still run next year.

The trade is that you have to point at that private copy on purpose, rather than
typing a plain `python`. Typing plain `python` would reach for the shared pile,
which does not have this project's libraries, and you would see an error saying
a module could not be found. On macOS it usually fails one step earlier, with
`command not found`, because there is no `python` on the system at all, only
`python3`. The `run` launcher below does that pointing for you.

`venv` is part of Python itself, so there is nothing extra to install. Other
tools do the same job more comfortably, `uv` and `poetry` among them, but each is
a separate program you would have to install first, and this project would rather
run on a plain Python and nothing else.

It also makes removing the project simple. Delete the folder and it is gone.
Nothing was ever installed anywhere else on your computer.

### The `run` launcher

`run` hands whatever you type after it to the Python inside `venv`, so you do
not have to write that path out every time. You can now run a search:

```bash
./run scripts/find_leads.py "bakery Novi Sad"
```

On Windows the launcher is `run.bat`. Command Prompt finds it in the current
folder on its own. PowerShell, like macOS and Linux, deliberately does not, so
there it needs `.\` in front:

```
run.bat scripts/find_leads.py "bakery Novi Sad"
.\run.bat scripts/find_leads.py "bakery Novi Sad"
```

The first line is for Command Prompt, the second for PowerShell, and every
`./run` command further down changes the same way. If you would rather see what
is happening, this is the same command on macOS and Linux:

```
venv/bin/python scripts/find_leads.py "bakery Novi Sad"
```

Both work. If `./run` says `permission denied`, you downloaded a ZIP rather
than cloning, and a ZIP drops the flag that marks a file runnable: run
`chmod +x run` once, or type `sh run` instead.

The search above needs no account and no key, using OpenStreetMap. Read on if
you want the better data.

## Adding your API keys

Two services can be connected. Neither is required to start.

**Pexels** provides the photographs. It is free, has no paid tier, and never
asks for a card.

**Google Places** provides better business data, in particular ratings and
review counts, which two of the five ranking rules depend on. Without it the
tool uses OpenStreetMap, which is free but has no ratings, so the ordering is
rougher.

Create the file that holds your keys:

```bash
cp .env.example .env
```

Open `.env` in any text editor and paste your keys after the equals signs. The
file is ignored by Git and will never be uploaded anywhere.

[SETUP.md](SETUP.md) walks through creating both accounts, click by click,
including the quota that protects you from being charged. Read the Google
section before running anything against Google.

## Adding your details for the outreach messages

The messages sign off with your name and link to websites you have built. Put
those in `config.yaml`, under `outreach`:

```yaml
outreach:
  sender_name: "Your Name"
  portfolio_links:
    - url: "https://a-site-you-built.example/"
      what: "cafe, warm and quiet, one page"
```

Each message carries the one link closest to that business, picked by its
`what` line, so a grill owner gets the grill site and a cafe the cafe. One link
keeps a message to a stranger from looking like spam. To send more, raise
`portfolio_links_per_message` under `outreach`, or set it on the Settings page.
The `what` line doubles as the label next to the link.

Those two are yours rather than the project's, so there is a second place for
them: create `config.local.yaml` next to `config.yaml` and put them there
instead, or fill them in on the Settings page, which writes that file for you.
It is laid over the public settings when the tool starts and is ignored by Git,
so a `git pull` never collides with your name and a push never carries it.

If you will never update this project or share the folder, `config.yaml` is
fine and this file is not needed. [SETUP.md](SETUP.md#3-your-own-details)
covers it in full.

## Using it

### Searching from the terminal

```bash
./run scripts/find_leads.py "bakery Novi Sad"
./run scripts/find_leads.py "dentist Berlin" --limit 60
```

Add `--no-audit` to skip checking existing websites, which makes a search much
faster when you only want to see whether a place is worth searching at all.

The first words name the kind of business and the last ones the place. Without
a Google key, the kind is looked up in `osm_categories` in `config.yaml`, and it
does not matter whether you type it in Latin or Cyrillic, or with or without
č, ć, š, ž and đ: `pekara`, `пекара` and `kafić` each find every bakery or cafe
in that place. A word that is not on the list searches business names instead.

### Checking one website on its own

```bash
./run scripts/audit_site.py example.com
```

You get a score out of 100 and a list of problems written as sentences you can
quote to the owner, plus the email address the site lists, when it lists one.

**Emails from the business's own site.** Whenever a search checks websites, it
also looks for an email address on the site: on the front page, and when that
has none, on its contact page. An address on the business's own domain comes
first, then one such as `info@`. Only that one business's website is read, a
page or two, the way a person would read it. An address found this way goes
into the `email` column, never over one that is already there.

Every address, whether from the site or from OpenStreetMap, is also checked in
DNS. One whose domain does not exist or takes no mail is left out, because a
message that bounces counts against your mailbox with Gmail. The check says
nothing about whether that one mailbox exists; only sending tells you that.

### The table in your browser

```bash
./run app.py
```

Then open `http://localhost:5000`. This runs entirely on your own computer.
Nothing is published and no one else can reach it.

On macOS, port 5000 is also where AirPlay Receiver listens. If the page refuses
to load, or starting it fails with `Address already in use`, turn AirPlay
Receiver off in System Settings, under General, AirDrop & Handoff.

The page is a small command center with a menu down the left side:

- **Overview** counts what you have found, built and sent and how many
  businesses replied, a no included, shows the way from a search to a yes as a
  pipeline, and lists what is waiting on you: messages ready to send, follow
  ups that are due, a brief whose site was never built, an address that did not
  open. Below that are the latest things you did and the latest autopilot run.
- **Leads** is the table described here.
- **Autopilot** and **Settings** are covered
  [further down](#autopilot-one-city-start-to-finish).
- **Sites** shows every business folder in `brief.output_dir`, whether you
  built it by hand or the autopilot did, with one of its photographs and how
  far it got: brief, site, live, messages, sent. Each one opens its preview and
  its public address, and holds its three messages, the ways to reach the
  business and **I sent it**. A site that is still missing a step has a button
  that copies the Claude Code command for that step.
- **History** lists everything you have done, newest first and grouped by day:
  searches, status changes, autopilot runs, briefs, built and published sites,
  drafted and sent messages, and replies. It is read from the files the tool
  already keeps, so it reaches back to your very first search. A search opens
  on the Leads page and a run on the Autopilot page when you click it.

The Leads page shows your results as a table you can sort by clicking any
column. You can filter to businesses without a website, set a minimum rating or
review count, and set a status on each row, which is saved the moment you
choose it.
Each row links to the business on the map, to its website if it has one, and to
a search for its owner: the CompanyWall register for a business in Serbia, a
plain web search anywhere else. `contact_search` in `config.yaml` holds both.

### Preparing a website

The commands below are Claude Code commands. You type them in a Claude Code
session opened inside this folder.

They live in `commands/`, which Claude Code does not read on its own, so link
them into `.claude/commands/` once after cloning. From the project folder on
macOS and Linux:

```bash
mkdir -p .claude/commands
for f in commands/*.md; do ln -s "../../$f" .claude/commands/; done
```

That folder is ignored by Git. Because these are links and not copies, an
update that changes a command changes it here too. Open a new session
afterwards so the commands are picked up.

On Windows a link needs Developer Mode or an administrator prompt. Without
either, copy the files instead, and copy them again after each update:

```
mkdir .claude\commands
copy commands\*.md .claude\commands\
```

`.claude-plugin/plugin.json` describes the same folder as a Claude Code plugin:
its name, version, author and licence. Nothing above depends on it. It only
matters if the project is ever installed as a plugin, in which case Claude Code
reads the commands from `commands/` itself and the link step is not needed.

```
/build-brief <place_id or business name>
```

Looks the business up on the map and on its social pages, asks you a handful of
questions about it, including the colours it already uses and whether you have
gathered any of its own photographs, collects what is missing from Pexels, and
creates a folder containing `brief.md`, an `assets` folder, and an empty `site`
folder.

That folder lands on your Desktop. To keep client work somewhere else, set
`brief.output_dir`, in `config.local.yaml` if the path is personal to you, as
[SETUP.md](SETUP.md#3-your-own-details) explains:

```yaml
brief:
  output_dir: "~/Developer/sites"
```

The `~` is expanded, and the folder is created if it does not exist.

```
/build-site "Business Name"
```

Reads that brief, builds the website into `site`, then serves it and checks it
at phone width and desktop width before telling you it is done.

```
/draft-outreach <place_id or name>
```

Shows you who is overdue a follow up, then writes the three versions of the
message for the business you named.

The button labelled "Create brief" next to each row in the browser copies the
first command for you, already filled in with the right business.

```
/autopilot <place_id or business name>
```

Does all three for one business without asking anything, using the answers
saved on the Settings page. The autopilot below runs it for you; you only type
it yourself when the autopilot asks you to paste it.

### Autopilot: one city, start to finish

The **Autopilot** page does the whole job for a city:

1. You type a city, or press **Random city**, and optionally a trade. Leave the
   trade empty and it picks one from the trades ticked in the settings.
2. It searches that city, and takes the best few businesses that fit the
   settings: not contacted before, not built before, by default without a
   website and with a phone number to send the message to. Untick **Only
   businesses without a website** and it also takes businesses whose website
   the check scored below `audit.poor_website_below`, a broken one included,
   and never one with a good website. Tick **Only businesses with an email**
   to build only for the ones the Inbox can write to. One search finds fewer
   of those, so it suits a mixed run, which goes on to the next search until
   it has its sites.
3. For each one it downloads stock photographs, then has Claude Code write the
   brief, build the site, check it, and draft the three messages, all with the
   answers from the **Settings** page instead of questions. Several businesses
   are built at the same time, three by default.
4. Each business then shows a link that opens its site, the folder it is in,
   the three messages with a copy button each, and the ways to reach it.
5. You read the message, send it from your own account, and press **I sent it**
   with the channel you used, here or on the Sites page. That logs it exactly
   as `outreach.py --sent` does, so the follow up reminder works the same.

**Mixed runs.** **Mixed run** searches one trade and city after another,
taking the trades ticked in the settings and the cities they name, and takes
a couple of businesses from each search, two by default, until the run has its
sites. Leave it going overnight and forty sites come out spread over every
trade and many cities, rather than forty pizzerias in one city. Type a city
first to keep it to that city, or a trade to keep it to that trade. Building
starts as soon as the first businesses are picked, while the searching goes
on.

**From found.** Every search keeps all the businesses it found, up to 150,
while a run builds only a couple from each, so most of what earlier searches
found is never looked at again. **From found** builds from those instead and
searches nothing: it reads every leads file, takes the same fits a run would,
at most **Sites from one search** from each earlier search, and builds the best
of them first, **Sites per run** in all. The trade and city come from the
file's name. Type a city or a trade first to keep it to that one. From a
terminal: `./run scripts/autopilot.py run --found`.

**Continue.** A run that was stopped, or cut off because the page was closed
or restarted, perhaps while it waited for the plan to reset, shows **Continue
the unfinished sites**. Each site that has a Claude Code session carries on in
it from where it stopped; the others start over. Sites that could not be
prepared, for example because their photographs never arrived, count as
unfinished too. One that another run has built in the meantime is not built
again. From a terminal: `./run scripts/autopilot.py continue 20261217-230505`.

**Stop** ends a run at any point, the search included. A search already sent
to the map server still finishes on its own, and its businesses appear on the
Leads page.

The manual way stays exactly as it was. The Leads page, the questions
`/build-brief` asks and the other commands are untouched by any of this.

**Random cities** come from `autopilot.cities` in `config.yaml`: cities whose
urban area holds about a million people or more, each with its country and the
language its sites are written in. The Settings page says whether the random
choice comes from the United States, from English-speaking countries, from
Europe or from the whole list. You can also type any city by hand; one the list
does not know gets its site language decided while the brief is written.

**The Settings page** holds the answers `/build-brief` would otherwise ask for:
the FAQ and careers sections, the rating, the animations, AI images, the site
language and the stack, plus how many sites a run makes, how many of them are
built at the same time, which model Claude Code uses and at what effort, from
low to max, and what counts as a fit. They are saved to
`data/autopilot_settings.json` on your computer and laid over the defaults in
`config.yaml`. Under **You and your messages** the same page edits
`config.local.yaml` for you: your name, the portfolio links, your own rules for
every message, the follow up delay, the default site language and the folder
the sites go into.

**The demo link is always in the message.** Once a site is published, all three
messages carry its address on its own line, and never ask whether the owner
wants the link. When publishing is off or the address did not open, the line
reads `[link to the demo]` so you can paste it in.

**Claude Code has to be logged in for the building.** The searching and the
photographs are plain Python, but the brief, the site and the messages need
judgement, so the page starts Claude Code for each business in the background.
It looks for it on its own, including the copy inside the Claude desktop app.
Log it in once: open Terminal, run `claude`, or the path the Settings page
shows, type `/login`, and follow the browser. **Check Claude Code** on the
Settings page then tells you whether it answers.
[SETUP.md](SETUP.md#4-claude-code-for-the-autopilot) walks through it.

Until it does, a run stops after the photographs and shows one command per
business, `/autopilot` followed by its `place_id`. Paste it into a Claude Code
session in this folder and it does the rest without asking, and the page picks
up the site and the messages when it is done.

What Claude Code may do while it runs on its own is fixed in advance: read
files, write inside the folder the sites go into and inside `data/autopilot`,
and run this project's Python scripts. Everything else is refused, and it has
no web access. That is why `scripts/add_gsap.py` brings in a local copy of GSAP
when the animations are on. Each site it builds goes through
`scripts/check_site.py`, which checks the title, the description, the viewport,
one `<h1>`, the structured data, every image path and alt text, and that no
lorem ipsum is left.

**Publishing.** With a Cloudflare API token in `.env`, each finished site is
published on Cloudflare Pages at its own address, such as
`golden-crust-chicago.demos.pages.dev`, and that address goes into the three
messages, so you only have to send them. The card shows it as **Live at**. All
the demos share one Pages project, named under **Publishing** on the Settings
page, so Cloudflare's limit of 100 projects is kept for the businesses that say
yes. Once one does, **Move to its own project** on its card on the Sites page
gives it a project of its own, ready for their domain. Without a token, or with
**Publishing** switched off on the Settings page, sites stay on your computer
as before. A site built by hand goes online the same way:

```bash
./run scripts/deploy_site.py "$HOME/Developer/sites/Golden Crust"
```

[SETUP.md](SETUP.md#5-cloudflare-pages-for-publishing-the-sites) covers the
token. The free plan allows commercial use.

**Watching it work.** While a site is being built, its card shows what Claude
Code is doing at that moment, the step count and the model. Once it is done, the
card says which model built it at what effort, how many minutes of work it took,
and gives the command that opens that Claude Code session in a terminal, so you
can keep working on the site there, for example to change the colours. These
sessions do not show in the Claude desktop app's sidebar, which only lists
sessions the app started itself. The run also shows how much of your Claude
plan's five-hour and weekly limits is used.

**Reaching the business.** Under the messages, each business lists every way
to contact it that is known: a phone call, WhatsApp with the short message
already typed in, Viber, an email link with the subject and text filled in, and
its Instagram, Facebook, website and Google Maps listing. The email, Instagram
and Facebook come from OpenStreetMap, which has them for some businesses. Where
one is missing, a link searches the web for it. Every link only opens the app;
nothing is sent until you press send there yourself.

While a run is going on a Mac, the computer is kept awake, so a locked screen
does not stall it. Closing the lid still puts it to sleep.

**What a run costs.** Each site is one full Claude Code session, which comes
out of your Claude plan's usage the same way typing the commands yourself
would, and takes several minutes. Building several at once uses no more in
total, it only uses it sooner, so a plan near its five-hour limit can run out
in the middle of a run. **Sites per run** and **Sites built at the same time**
on the Settings page keep that in hand. Pexels costs four to eight calls per
business, as always, and allows 200 an hour, which is about 35 sites. A longer
run that uses them up waits and asks again every `autopilot.photo_wait_seconds`,
and its cards say so. After `autopilot.photo_wait_max_seconds` it gives up on
that site, since the hourly limit has freed up by then and only the monthly one
is left to blame.

**A run leaves part of your plan free for you.** It pauses itself at 75% of
the five-hour session and at 75% of the weekly limit, so the rest is there
for your own work. It reads the same numbers `/usage` shows in Claude Code,
once a minute, which runs no model and costs nothing, and it reads them before
each site too, so it does not start one while you are over the line yourself.
With the year-long token from SETUP section 4, `/usage` shows no plan
numbers, so it sends Haiku one word instead, about 900 tokens a minute, or
around a cent an hour at Haiku's prices.
The builds going on stop where they are, even halfway through a site, and the
run page says when the limit resets. A couple of
minutes after that they carry on by themselves from where they stopped, in the
same Claude Code session, and the businesses not started yet follow. Both
numbers are on the Settings page, as **Pause at this % of the five-hour
session** and **Pause at this % of the weekly limit**. The share counts
everything on your plan, so your own use while a run goes on counts too.

`./run scripts/autopilot.py plan-usage` prints those numbers at any time.

**Disk space.** A finished site takes about 13 MB on the Mac: a few MB for its
folder, mostly photographs, the same photographs again as the stock copy in
`assets/stock`, and a few MB of Claude Code logs. When a run ends it deletes the
stock copy of every site that has its page and its messages, since the site
folder holds its own copies, and run logs older than
`autopilot.keep_logs_days`, 30 by default.
`autopilot.delete_stock_copy_when_built` turns the first off.
`./run scripts/autopilot.py tidy` does the same at any time.

The same runs from a terminal:

```bash
./run scripts/autopilot.py run --random
./run scripts/autopilot.py run --city Chicago --trade bakery
./run scripts/autopilot.py run --random --no-build
```

`--no-build` stops after the photographs and prints the `/autopilot` command
for each business, which is what happens anyway when Claude Code is not
logged in.

### The Inbox: sending and reading from the dashboard

With a mailbox of your own connected, as section 6 of
[SETUP.md](SETUP.md#6-a-mailbox-for-sending-and-reading-the-messages) explains,
the **Inbox** page shows its inbox and its sent mail, opens each message and
answers it. A message from a business you wrote to carries that business's
name, and what they answered can be logged right there.

On the Sites page, **Send email** opens the drafted email with the business's
address, the subject and the text already filled in. You read it, change what
you like, and press **Send**: it goes out from your mailbox and is logged as
sent, the same as **I sent it**. Writing to the same business again counts as
the follow up. **New messages a day, at most**, under **Mailbox** on the
Settings page, keeps a new mailbox inside its warm up plan; replies are never
held back by it.

Before a new message goes out, the domain of the address is looked up in DNS.
When it has no working mail server, nothing is sent and the window says why, so
you can look for another address instead of collecting a bounce. When the
lookup itself gets no answer, the message goes out as usual.

When no search found the business's email, its card has a field for it
instead. Type in the address you found yourself and press **Write email**: it
is saved into the leads file, so a later search keeps it, and the drafted
email opens ready to send the same way.

When you cannot find any way to reach a business, **No contact found? Delete
this site** on its card removes it for good, after you confirm. It takes the
demo address off Cloudflare, removing its deployments from the shared
project, or deleting the project when the site has one of its own. Then it
deletes the site folder, its stock photographs, its saved answers and its
entries and logs in the autopilot runs. The business stays in the leads file
marked **No contact found**, so no run builds it again. If Cloudflare refuses,
nothing is deleted. A business you have already written to cannot be deleted
this way.

```bash
./run scripts/mail_account.py check
```

logs in to read and to send, and sends nothing.

### Keeping track of who you contacted

Nothing is recorded when a message is drafted, because drafting is not sending.
Once you have actually sent one, record it:

```bash
./run scripts/outreach.py --sent "Business Name" --channel email
```

The business can be given by its name or by its `place_id`. If two businesses
share the name, the command says so and asks for the `place_id` instead.
`--channel` is one of `email`, `viber`, `whatsapp` or `instagram`, the list kept
in `outreach.channels` in `config.yaml`.

When a reply comes in:

```bash
./run scripts/outreach.py --answered "Business Name" --response interested
```

`--response` is `interested`, `declined` or `"no answer"`. To list everyone who
has not replied within `outreach.follow_up_days` of being contacted, four days
by default:

```bash
./run scripts/outreach.py --due
```

The record lives in `data/outreach.csv`. On the Sites page, once a send is
logged, **Their answer** records the reply the same way.

**What works**, at the bottom of the Overview page, adds it up by trade and by
city: how many sites were built, how many were sent, how many businesses
replied and how many were interested. A business you wrote to still counts
after its site is deleted. After a few hundred mixed sites, that table says
which trades and which cities to put the next runs into.

## Where your results are kept

Every search writes a file into the `data` folder, named after what you
searched for, for example `data/leads_bakery-novi-sad.csv`. Cyrillic is spelled
out in Latin for the name, so `пекара Нови Сад` and `pekara Novi Sad` are the
same search and share one file.

The columns `email`, `instagram` and `facebook` are filled from OpenStreetMap
where the map has them. The last one, `status_changed_at`, is when you last
changed the status of that row, which is how the History page knows. Files from
before those columns existed still open, and gain them the next time they are
saved.

That file is the database. There is no database.

A `.csv` file is a plain table that opens in Excel, in Google Sheets, or in any
text editor. Run the same search again a month later and the tool updates the
existing file rather than replacing it: business details are refreshed, and
anything you typed by hand is left exactly as you wrote it. That covers the
status, and the address, phone, opening hours, rating and review count where
the source has none of its own to offer.

### What `place_id` is

Every business in your results carries a `place_id`. That is the identifier the
data source uses for that one particular business. From Google it looks like
`ChIJN1t_tDeuEmsRUsoyG83frY4`. From OpenStreetMap it looks like
`osm:node/4031258789`.

It exists because names are not reliable. Three businesses in the same city can
all be called Caribic. The same business can be spelled two different ways a
month apart, because a volunteer corrected the map. Addresses are often missing
altogether.

The identifier is what lets the tool run the same search again next month and
recognise that a row is the same business as before, so it can refresh the score
while leaving what you typed by hand exactly as it was. Without it, a business
whose name had been corrected would come back as a second row and you would
contact the same owner twice.

You never have to type it or read it. You only copy it when a command asks for
one, and the "Create brief" button next to each row does that for you.

### Why a plain file instead of a real database

A database is worth its complexity when several people write to it at once, when
there are hundreds of thousands of records, or when you need to ask complicated
questions of the data. None of that applies here. You are one person, on one
computer, with a few thousand rows at most.

What a plain file gives you instead:

- You can open it and read it. When something looks wrong, you see it with your
  own eyes rather than needing a program to look for you.
- You can edit it by hand. The status column is meant to be typed into, and a
  spreadsheet is the natural place to do that.
- Backing up is copying a file. Sending your results to someone is sending a
  file.
- There is nothing to install, nothing to start, and nothing to migrate when a
  column is added.

The honest drawbacks: if you leave the file open in Excel, Windows locks it and
the tool cannot write, so it will tell you to close Excel and try again. And
everything in the file is text, so the code converts numbers on the way in and
out.

If this ever grows past ten thousand businesses, or two people start using it at
once, a database becomes the right answer. Until then it would be solving a
problem you do not have.

## Costs and staying inside the free allowance

Pexels is free with no card involved.

Google is different and deserves care. Google will not answer at all until you
have added a card, and there is no way around that. What protects you is a
quota.

The tool asks Google for phone numbers, ratings and review counts. Those are
Google's more expensive fields, which puts each search in the tier with the
smallest free monthly allowance, around 1,000 calls per month. This project
therefore stops itself at 900 calls per month, counted in `data/usage.json`.

That counter is your second line of defence, not your first. Set a daily quota
in the Google Cloud Console as well, following
[SETUP.md](SETUP.md#2-google-cloud--places-api-new). Only the quota can actually
refuse a call. The counter in this tool can only stop this tool, and a budget
alert emails you without stopping anything.

For scale, one search that pulls its full results costs 3 calls and returns up to
60 businesses, so 900 calls is roughly 300 full searches a month.

## Things it will not do, on purpose

**It never sends a message by itself.** It writes drafts. You send them from
your own account, or from the Inbox page, where nothing leaves until you press
**Send** on that one message. The only login it ever holds is the app password
of your own mailbox, in `.env`, and only when you set the Inbox up. It has none
for Viber, WhatsApp or Instagram, and it should never be given one. The
autopilot is no exception: it stops at the drafted message.

**Google's photographs never end up on a website you build.** Those pictures
belong to the owners and the customers who took them. The tool never downloads
them at all: to see what a place looks like, it gives you a link to open, the
same as everywhere else. Every image that goes on a site comes from Pexels or
from the client.

**Nothing is scraped.** Not Google Maps, not the company register, not
Facebook or Instagram. The tool builds links for a human to click. The one
thing it reads by itself is the business's own website, a page or two, while
it checks that site.

**Google's terms allow their data to be kept for 30 days at most**, with one
exception: the `place_id`, the identifier of a business, may be kept forever.
Treat the files in `data` as a working copy, not an archive.

## Using it with something other than Claude Code

Most of this project has nothing to do with any assistant.

Every Python script is an ordinary command line program. Searching, ranking,
checking websites, downloading photographs, sorting images, the record of who
you contacted, and the whole browser interface all run on their own. You can use
them from a plain terminal with no assistant at all.

What remains are the places where judgement is needed: describing what a place
looks like, saying what is in a photograph the owner took, writing the website,
and writing the message. Those are the Claude Code commands. The autopilot runs
everything else on its own, and with `--no-build` it needs no assistant at all.

If you use a different assistant, `CLAUDE.md` in this folder holds the project
rules, and the files under `commands` hold the procedures. Both are plain
English. Hand them to your assistant and it can follow them.

## Licence

MIT. See [LICENSE](LICENSE).

Photographs downloaded from Pexels through this tool stay under the Pexels
licence. Each such folder ships a `sources.json` naming the photographer and
linking the page the photograph came from. Photographs a business supplies
remain theirs.
