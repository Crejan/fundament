"""Bindings: `bind_<name>(site, host) -> {input: value}`, one per profile row's `bind`.

A binding turns model queries into a role's typed inputs, under the role's own input
names (`profile-table.md` 3.4); the profile row names it and the loader refuses a row
whose binding does not exist here. Each binding arrives with the role that consumes it;
none has yet.
"""
