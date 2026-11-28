# mail-bridge privacy policy

mail-bridge is a personal, self-hosted tool. Each copy is run by one person, on their own
machine, to read their own mailboxes. There is no hosted service, no company and no other users:
the person who runs it is the only person whose mail it touches.

## What it reads

- With the owner's sign-in, it reads the owner's own mail through read-only access:
  `https://www.googleapis.com/auth/gmail.readonly` for Gmail and `Mail.Read` for Microsoft
  mailboxes. It cannot send, delete, move or mark mail.
- From each new mail it looks at the sender, the subject, the date and the text, only to check
  them against keywords and senders the owner chose.

## What it keeps, and where

- Everything stays on the owner's own machine: the sign-in grants, in owner-only files, and a
  small database of which mails were already reported.
- When a mail matches, it sends the owner a short note on their own machine: the sender, a
  shortened subject, the date and a link to the mail. Never the mail's text.
- The owner may let their own software agents, running on their own machine under the owner's own
  accounts, fetch the text of one matched mail on request (`mail-bridge read`). Which agent tools
  the owner uses, and those tools' own terms, are the owner's choice.
- Nothing is sent to the authors of mail-bridge or to anyone else. There is no analytics, no
  advertising and no selling or sharing of data.

## Google user data

mail-bridge's use and transfer of information received from Google APIs adheres to the
[Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy),
including the Limited Use requirements. Gmail data is used only for the owner's own
notifications and reads described above. mail-bridge does not use it for advertising, does not
sell or transfer it to anyone, and does not use it to train models.

## Removing access

The owner can revoke the access at any time: for Google at
<https://myaccount.google.com/permissions>, for Microsoft at <https://myapps.microsoft.com> (work
or school) or <https://account.live.com/consent/Manage> (personal). Deleting the tool's data
folder removes everything it stored.

## Contact

Questions go to the issue tracker of this repository.
