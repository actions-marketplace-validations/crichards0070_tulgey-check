# Tulgey free check

Looks for five costly mistakes in apps that take payments, and explains each one in plain words. It is free, it runs on your own computer or in GitHub, and it sends nothing anywhere.

| It looks for | Why it matters |
|---|---|
| A settings file with passwords or keys in the project | Anyone who can see the code can use them |
| Live Stripe, Amazon or GitHub keys, or a private key, written in a file | Same, and old copies stay in the project's history |
| A price that comes from the customer's browser | A customer can pay one cent for a full order |
| A "paid" message that is trusted without checking who sent it | Someone can fake a payment |
| A Supabase table with no rule for who may read it | Strangers may be able to read your customers' data |

## Run it on your computer

You need Python 3.9 or newer.

```
python3 tulgey_free_check.py path/to/your/project
```

## Run it on every change in GitHub

Add a file named `.github/workflows/tulgey.yml` to your project:

```yaml
name: Tulgey free check
on: [push, pull_request]
permissions:
  contents: read
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: crichards0070/tulgey-check@main
```

A change gets a red mark when one of the five is found. The run's summary page says what and where.

If you have looked at something and it is fine, put a comment with `tulgey-ignore` on that line or the line above it, and it is left out from then on.

## What it cannot do

It looks for these five mistakes only, with simple text matching. It can miss them, and it can be wrong. A clean result does not mean your app is safe. In a Git project it reads only the files Git tracks, so a private `.env` file that was never added is not reported. It skips folders that hold downloaded or built files, such as `node_modules`, `vendor`, `dist` and `build`, and files over 1 MB.

## The full audit

The full Tulgey audit checks an app's code and its live website, and comes with a written report. Here is a [sample code check report](sample-report/report.html) for a shop we made up (download the file and open it in your browser). Details are at [sivilltd.com/tulgey](https://sivilltd.com/tulgey).

The code in this project is free to use under the MIT License. The security requirement text in the sample report is from OWASP ASVS, under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

## Questions and mistakes

If the check is wrong about your project, open an issue. Do not paste real keys or passwords into it.

Sivil Consults LTD Co, info@sivilltd.com
1209 Mountain Road PL NE, #13347, Albuquerque, NM 87110, 402-870-6660
1020 Leavenworth Street, #330, Omaha, NE 68102, 531-207-4113
