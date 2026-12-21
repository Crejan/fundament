"""Product-fixed names shared by the library, the kit role and the unit templates.

One home: the role's templates and the observability sweeper are tested against these.
"""

# Set by every unit (`Environment=FUNDAMENT_UNIT=%n`) so a lock holder names its unit.
UNIT_ENV = "FUNDAMENT_UNIT"
# Carried by a long-running unit, so a new kit build changes the unit and its handler restarts it.
BUILD_ENV = "FUNDAMENT_HOST_KIT_BUILD"
# Temp files of `atomic_write`; the textfile collector's sweeper removes leftovers by it.
TEMP_PREFIX = ".fundament-"
# Every metric family of the product; alert rules are one contract for every site.
METRIC_PREFIX = "fundament_"
# Bare command names resolve over this and never over the process PATH (cron's lacks sbin).
SYSTEM_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
