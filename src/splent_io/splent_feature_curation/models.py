from splent_framework.db import db


class Curation(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    def __repr__(self):
        return f"Curation<{self.id}>"
