# Sketch Approval Centre

A local register for design sketches. Designers upload sketches, reviewers approve or return them with
written feedback, and an optional AI model running on the same computer gives advice. People make every decision.

It needs Python 3.9 or newer and no other packages. Files stay on your computer. Outgoing email, if you
turn it on, contains a status and a link, and can contain design file names.

## Try the online demo

**Live demo: https://sketch-approval-centre-demo.onrender.com**

A shared demo runs there with sample sketches. Sign in as a designer, reviewer or viewer with the password
`demo-password`. It resets every hour, so don't upload anything private. The local AI review, email and
password changes are switched off there.

To run your own copy of the demo on [Render](https://render.com) (free plan), click
[Deploy to Render](https://render.com/deploy?repo=https://github.com/parikshithsdj-hue/sketch-approval-centre).
It uses `render.yaml`. To run it on your own computer instead:

    DEMO=1 PORT=8790 HOST=127.0.0.1 SCARLETT_DATA=/tmp/demo-data python3 studio.py serve

## Start

1. Put this folder somewhere permanent.
2. Copy `team.example.json` to `team.json` and enter your own team. Skip this if `team.json` is already there.
3. **Mac:** open Terminal, type `cd ` (with a space), drag this folder onto the window, press Return, then run:

       python3 launch.py

   Or double-click `START-MAC.command`, which opens the register directly. macOS may block it because it was downloaded; if so, use Terminal.
   **Windows:** double-click `START-WINDOWS.cmd`.
4. The register opens in your browser. On the first start, it shows
   **Create accounts**: one password per person. **Save them: they are shown once.**
   For the numbered options below (email, AI model, backup, password reset as option 5), run `python3 launch.py menu`.
5. The register opens at http://127.0.0.1:8765. Keep the launcher window open while using it.

## Turn on the AI review

1. Install an open-source model server: [Ollama](https://ollama.com).
2. Get a model that can read images (several GB):

       ollama pull qwen2.5vl:7b

3. In the launcher choose option 3 and pick the model from the list. LM Studio and llama.cpp also work.
   Ollama's own window is a separate chat and is not needed. Models marked *cloud* are refused, because they
   would send sketches off this computer.
4. Use it in one of these ways:
   - A reviewer clicks **Request local AI review** on a pending sketch.
   - Launcher option 6 reviews every pending sketch that has no advice yet.
   - An MCP client runs `agent.py`. Set its command to your Python and its argument to the full path of
     `agent.py`. A cloud-based client would send your designs outside the office, so choose a local one.

PDFs are turned into pictures on your computer first, up to 4 pages. This is built in on macOS. On Windows or
Linux install Poppler (`pdftoppm`); without it, review PDFs by hand.

## Many designs at once

Choose up to 100 files (48 MB in total) in one upload: one file is one design. **Collection for all files** fills
every row. Designs are shown one at a time in the order you chose the files. Use **Previous / Next design** or the
left and right arrow keys. After each decision the next pending design opens by itself.

## Roles

| Role | Can do |
| --- | --- |
| designer | Upload, assign design IDs, see feedback, submit revisions, cancel an upload, delete designs |
| reviewer | Upload, see feedback and submit revisions, plus approve, return or reject with feedback |
| overview | Read only |

A new revision starts with no approvals. Reviewers can change a decision on the current revision; every decision stays
in the feedback history. An approval by one reviewer cannot be overturned by another: they can only add their approval.
Deleted designs leave the register for everyone and free their design ID; the pictures and history stay in the
database (`deleted` table), so a mistake can be recovered.

## Settings in team.json

`id_prefix` and `products` define valid design IDs (`EX26-ABC-ER-0042`). Each annual number can be used once
per year. `folder_root` and `folder_labels` name the folders in **Download manual design folder**.

## Email

Launcher option 2 asks for your SMTP server. Messages wait in a queue until it is set.

## Passwords

After signing in everyone goes straight to the register. Anyone still using a password set by the office sees a
reminder and can choose their own with **Change password** (12 or more characters). Launcher option 5 resets one account.

## Scanned sheets with several designs

In **Upload designs**, tick *Each file is a scanned sheet with several designs*. The register finds every design on the
sheet (the office template: frame, header, then a grid with each sketch's handwritten ID above it), cuts each one out
with its ID and any ticks or initials, and makes a white square picture of it, up to 2000 × 2000. Products drawn one
above the other are separated too. Scan at 600 dpi for the clearest details. Untick any that look wrong, then
save: each becomes its own design for review. The full sheet is not kept. This runs on the office computer with macOS's
own tools; no picture is sent anywhere.

## Other devices

**Same office network:**

    python3 studio.py serve --lan

This keeps http://127.0.0.1:8765 on this computer and adds an encrypted address on port 8766 for other devices,
which it prints. The certificate is made on this computer, so each browser warns until that device installs
`data/office-ca.pem` (copy it by AirDrop or USB stick, not over the warning page) and trusts it. It vouches for this
computer's name only, and its signing key is thrown away, so use the name link: the number link always warns. Without
installing it, compare the SHA-256 fingerprint the register prints with the one in the browser before continuing. To
replace the certificate, for example after renaming the computer or when it expires after about two years, delete
`office-cert.pem` and `office-key.pem` in `data/`, restart, and install the new `office-ca.pem` on each device. With a certificate from IT use
`--host 0.0.0.0 --cert cert.pem --key key.pem` instead.

**Outside the office:** use a private VPN. Do not forward a port from your router.

Wrong passwords are limited to 8 for each account and device every 5 minutes.

## Backup and upgrade

Everything is in `data/studio.sqlite3`. Launcher option 4 makes a safe copy. To upgrade, back up, stop the app
and replace the program files, keeping `data/` and `team.json`. `SCARLETT_DATA` sets another data folder.

## Test

    python3 -m unittest discover tests

## Licence

MIT, see [LICENSE](LICENSE). Company logos are not part of the licence. The app works without one; to show
yours, add it as `logo.png`.
