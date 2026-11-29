from app.extensions import db


class Location(db.Model):
    """Hierarchical All-India Location: Country -> State/UT -> District -> Taluk/Tehsil -> Village/City."""

    __tablename__ = "locations"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, index=True)
    code = db.Column(db.String(20), nullable=True)
    level = db.Column(
        db.String(20), nullable=False, index=True
    )  # country, state, district, taluk, village_city
    parent_id = db.Column(
        db.Integer, db.ForeignKey("locations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    __table_args__ = (
        db.UniqueConstraint("name", "level", "parent_id", name="uq_location_name_level_parent"),
    )

    parent = db.relationship("Location", remote_side=[id], backref="children")

    def hierarchy_chain(self) -> list["Location"]:
        """Return chain from top ancestor down to self."""
        chain = []
        current = self
        seen = set()
        while current is not None and current.id not in seen:
            seen.add(current.id)
            chain.append(current)
            current = current.parent
        chain.reverse()
        return chain

    def display_label(self, include_country: bool = False) -> str:
        chain = self.hierarchy_chain()
        parts = [
            loc.name
            for loc in chain
            if include_country or loc.level != "country"
        ]
        # Display specific -> broad (e.g., Mandya, Karnataka)
        return ", ".join(reversed(parts)) if parts else self.name

    def descendant_ids(self) -> list[int]:
        """Collect self id and all descendant location ids (for broad state/district filtering)."""
        ids = [self.id]
        queue = [self.id]
        while queue:
            batch = Location.query.filter(Location.parent_id.in_(queue)).all()
            queue = [loc.id for loc in batch if loc.id not in ids]
            ids.extend(queue)
        return ids

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "code": self.code,
            "level": self.level,
            "parent_id": self.parent_id,
            "label": self.display_label(),
        }
