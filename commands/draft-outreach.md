---
description: Draft the three outreach messages for one lead
argument-hint: <place_id or business name>
allowed-tools: Bash, Read, Glob
---

Draft the messages for `$1`. You write them. You never send them, and this
project holds no credentials for any messaging account. That is deliberate.

`{venv python}` below is the Python inside `venv`: `venv/bin/python` on macOS and
Linux, `venv/Scripts/python.exe` on Windows. Check which of the two exists in the
project folder and use that one. Never a bare `python`.

Substitute every `{...}` before running a command. Never paste one into a shell
as it stands.

## 1. Show what is outstanding first

```
{venv python} scripts/outreach.py --due
```

Report anyone waiting on a follow up before anything else, oldest first. If
`$1` is empty, stop there — the list was the point.

## 2. Gather the material

```
{venv python} scripts/build_brief.py "$1" --info
```

Read the business folder if it exists. It is named after the business and sits
in `brief.output_dir` from `config.yaml`, which a `config.local.yaml` may
override, or on the Desktop when that is empty. From it, read `brief.md` for the
style, the sections and what the photographs show, and `site/` to see whether
the site is actually built. Never claim a site is ready when `site/` is empty.

The brief marks each photograph as stock or the business's own. That decides
what the message may say about them, so read it before writing point 4 below.

When the folder holds `deploy.json` and its `public` is true, its `url` is
where the site is published. Put that address itself into every version, on its
own line, before the portfolio links. Never ask whether they want the link and
never offer to send it later: the point is that they can open the demo the
moment they read the message.

When there is no `deploy.json`, or `public` is false because the address did
not open when it was checked, write `[link to the demo]` on that line instead,
so the address can be pasted in once the site is published, and say so when you
hand the messages over. Still never turn it into a question.

Read `outreach.sender_name`, `outreach.portfolio_links` and
`outreach.message_rules` from `config.yaml`, which a `config.local.yaml` may
override. They are personal, so that is where they usually are, and
`config.yaml` ships them empty. Read both files before deciding any is missing.
The Settings page in the browser edits them.

If the name or the links really are empty, say so and ask, rather than
inventing a link or signing with a made up name. Having no message rules is
normal.

Send `outreach.portfolio_links_per_message` of them in each version, one by
default, never more. Every extra link in a message to a stranger makes it look
more like spam. When the list holds fewer, send them all.

Each entry carries a `what` describing the kind of business it was built for.
That decides which ones go: pick those closest to this prospect's trade, so a
grill owner gets the grill site and a cafe the cafe. Where there is room, label
each link with its `what` so the reader knows what it is before opening it.

## 3. Write three versions

All three in the language the brief names under **Site language**.

Every version must carry five things:

1. **One concrete detail about that specific business.** The neighbourhood, what
   they are known for, something from their reviews, something visible in the
   photographs. Generic praise reads as a mail merge and gets deleted.
2. **The site already exists, costs nothing to look at, and here it is.** Not
   an offer to build one and not an offer to send the link. It is built, and
   the demo link from step 2 is right there in the message.
3. **Links to previous work**: of `outreach.portfolio_links`, the
   `outreach.portfolio_links_per_message` closest to this business's trade.
4. **That the stock photographs are temporary** and get swapped for their own as
   soon as they say they are interested. Never let them think a stock room is
   theirs. `brief.md` marks every photograph as either stock or the client's
   own: when the site uses their own, say that you used their pictures instead,
   and drop this point altogether when none of the images are stock.
5. **Why they got the message, true to what is known.** When the brief's
   **Existing website** says none, say they have no website of their own. When
   it names one, never say they have none: give one or two of the problems
   under **Why this business**, in plain words, as the reason a new one was
   built, and say it can replace the current one at their own address. A site
   the check could not score, or one scoring `audit.poor_website_below` or
   more, is never called broken, slow or outdated.

Tone: a student who builds sites, writing to a person. Relaxed, direct, no
corporate vocabulary, no "dear sir or madam", no "revolutionise your online
presence", no emoji storm. Short sentences. It should read like it was typed
once, not generated.

Never invent facts about the business: no fake compliments about food you have
not eaten, no numbers, no claims about their revenue or their competitors.

Then follow every rule in `outreach.message_rules`. They come from the person
and win over the tone and length guidance here, but never over inventing
nothing, sending nothing, and carrying the demo link.

**Email** — subject line plus five to eight sentences. Enough room to explain
why they got the message.

**Viber or WhatsApp** — three or four sentences. No subject, no greeting
ceremony. Assume it is read on a phone between two other things.

**Instagram DM** — two or three sentences at most. The first line has to survive
being shown as a preview.

Those counts are the prose. The links sit under it as their own list and do not
count against them, which is what keeps a short message short while still
carrying all of them.

Print all three plainly so they can be copied.

## 4. Offer to log it

Do not log anything on your own, because writing a message is not sending it.
Tell them that once they have actually sent it, this records it and sets the
follow up:

```
{venv python} scripts/outreach.py --sent "{place_id}" --channel email
```

`--channel` is one of `outreach.channels` in `config.yaml`, which by default is
`email`, `viber`, `whatsapp` and `instagram`. The business can be given by its
name instead of its place_id, as long as no other business shares that name.

And when a reply arrives:

```
{venv python} scripts/outreach.py --answered "{place_id}" --response interested
```
