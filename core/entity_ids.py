"""Identity types shared by matching and result readers."""

# CSV imports store strings. Legacy callers and saved results may use integers.
EntityId = str | int
