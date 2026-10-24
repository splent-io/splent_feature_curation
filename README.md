# splent_feature_curation

The review queue of an OpenHubs hub (GV-2): what a curator looks at before
the hub acts on it.

- **Publications.** Where dataset's `DATASET_PUBLISH_POLICY` is `curated`,
  an account curation does not trust sends its dataset to review instead of
  publishing it. It waits, submitted, and nothing reaches the provider until
  a curator approves it; it is then published in the background, through
  the provider its owner chose. A rejection takes it back to a draft its
  owner changes and sends again, and its owner can take it back from review
  too. A dataset waiting for review cannot be changed: what is approved is
  what is published.
- **Withdrawals.** The owner of a published dataset asks for it to be
  withdrawn from its page, saying why. A curator withdraws it (its DOI then
  answers with a tombstone that says why, 451 for a legal reason) or rejects
  the request, and the dataset stays published.
- **The queue**, under Administration in the panel, for the accounts whose
  role is in `CURATION_REVIEWER_ROLES`, with the count of what waits on its
  menu entry. Every decision carries a note; the owner is mailed it, and the
  reviewers are mailed when something new waits (with the mail feature).

curation is the reviewer of dataset's policy (`PublicationReviewer`): a
product whose policy is `curated` installs it, or it does not start. It
changes datasets only through dataset's services, and keeps the requests
and who decided them in its own table, `curation_request`.

## Who is trusted

`CURATION_TRUSTED_ACCOUNTS` says which accounts publish without review on a
curated hub:

| Value | Trusted |
|-------|---------|
| `none` | no account: every publication is reviewed |
| `published` (default) | an account with a dataset published on the hub |
| `carried_over` | an account carried over from an older site (auth's `account_origin`) with a dataset published, the history uvlhub 2.12 gave it (D4) |

Whatever the value, a curator is trusted, and an account one of whose
datasets was withdrawn as spam or malware is not. A trusted account still
confirms its address first, as dataset's `verified` asks.

## Parameters

| Key | Default | |
|-----|---------|-|
| `CURATION_TRUSTED_ACCOUNTS` | `published` | who publishes without review |
| `CURATION_REVIEWER_ROLES` | `["admin"]` | the roles of the curators (`admin`, `staff`) |
| `CURATION_NOTIFY_REVIEWERS` | `true` | whether the curators are mailed what is new |

## In the model

An optional `curation` node, which `publish_curated` (the `curated` value of
`DATASET_PUBLISH_POLICY`) requires. `docs/openhubs_spl.uvl.patch` is the
change of `splent_spl_openhubs/openhubs_spl.uvl`.

## Develop

```bash
splent feature:test curation --with dataset
splent feature:contract splent_feature_curation --write
```

It needs dataset 0.8.0, the release with the policy: until it is out, its
tests take dataset's working copy (`--with dataset`).
