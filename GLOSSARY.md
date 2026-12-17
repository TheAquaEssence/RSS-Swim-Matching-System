# Fixed bookings

- **Run** processes one **slot**, a single 30-minute interval on one day.
- **Roster row** is a booked class with one swimmer (individual) or two (fixed pair).
  A class ID identifies the booking. Swimmer and instructor IDs identify people.
  These are strings, so `001` and `1` differ. Row numbers and array indexes carry no identity.
- **Available pool** comes from the supplied slot list. A **profile** describes
  a person's traits and qualifications. A saved profile cannot add availability.
- **Kept assignment** retains a reviewed instructor when eligible. A **continuity
  claim** asks for a previous instructor from selected history. A **proposal**
  records the run's result, including unassigned bookings. It does not update history.
- **Session** labels a history source. **Count** records supplied teaching sessions.
  For one swimmer and instructor, A with four and B with three give seven.
  Repeating B leaves seven. This proves no consecutive streak. Conflicting
  instructors without reliable order skip continuity only for that swimmer.

See the [product contract](docs/product-contract.md) and
[history decisions](docs/decisions.md#unordered-teaching-history-and-effective-references).
