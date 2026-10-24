"""A publication provider and a mail service for the tests: what they were
asked lives in memory. dataset's own (its tests/providers.py) does not ship
in its package, so a neutral app has none of it."""

import zipfile

from splent_io.splent_feature_dataset.publication import (
    DOI,
    DepositionProvider,
    Record,
)


class FakeProvider(DepositionProvider):
    name = "fake"
    label = "Fake"
    pid_scheme = DOI

    #: record id -> {"published", "files"}
    records: dict = {}
    #: The methods called, in order.
    calls: list = []

    @classmethod
    def reset(cls):
        cls.records, cls.calls = {}, []

    def create(self, deposit):
        type(self).calls.append("create")
        record_id = str(1000 + len(type(self).records))
        type(self).records[record_id] = {"published": False, "files": None}
        return record_id

    def upload(self, record_id, package):
        type(self).calls.append("upload")
        with zipfile.ZipFile(package.path) as archive:
            type(self).records[record_id]["files"] = archive.namelist()

    def publish(self, record_id):
        type(self).calls.append("publish")
        type(self).records[record_id]["published"] = True
        return self.fetch_record(record_id)

    def fetch_record(self, record_id):
        published = type(self).records.get(record_id, {}).get("published", False)
        return Record(
            record_id=record_id,
            published=published,
            pid=f"10.5072/fake.{record_id}" if published else None,
            pid_scheme=DOI,
        )

    def delete_unpublished(self, record_id):
        type(self).records.pop(record_id, None)

    def update_metadata(self, record_id, deposit):
        type(self).calls.append("update_metadata")


class FakeMail:
    """MailService, as the tests register it: what it was asked to send."""

    #: (to, subject, body) of every mail.
    sent: list = []

    def send(self, to, subject, body, reply_to=None, *, html=None, sensitive=None):
        type(self).sent.append((to, subject, body))
        return True
