# backup_seed

The first backup of an entry whose repository holds nothing of it, once the service its dump reads
is installed.

Inputs, bound by `bind_backup_seed`: the entries of services (the kit's and preserve's), whether
the host writes, preserve's lock wait.

Traps: it runs after the service roles (phase `observe`), never beside `backup`, which must come
before them (it delivers the program, the settings and the units; a service type with a restore point
is restored inside its own role, after its install): a converge that stopped before a service was
installed leaves the repository made and empty, and a seed run there fails on a dump the service
does not yet answer. The question is asked again by the verb `reprovision`, so a first converge
seeds too, and a rerun after a stop does. A dry run asks nothing.
