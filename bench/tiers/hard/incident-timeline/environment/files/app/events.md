# Events of the outage on 14 March 2027

- E1: The database refused a connection for having too many clients, for
  the first time that morning.
- E2: The orders service started version 2.13.2.
- E3: The gateway timed out waiting for orders, for the first time.
- E4: Payments reloaded its fraud rules.
- E5: The orders service failed its health check, for the first time.
- E6: The gateway timed out waiting for orders, for the last time.
- E7: Payments could not connect to the database, for the first time.
- E8: The orders service started version 2.14.0.
- E9: Payments opened its circuit breaker for the database.
- E10: The database refused a connection for having too many clients, for
  the last time that morning.
- E11: The gateway found the orders service refusing connections.
- E12: Orders found its database pool exhausted, for the first time.
