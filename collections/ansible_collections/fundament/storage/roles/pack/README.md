# pack

Sends datasets and one archive from one host onto another's encrypted pool, one way. It runs
on the host that is written and reads the other by delegation; each stream is one pipe on the
controller (`zfs send` into `zfs recv`, `tar` into `tar`), since the two hosts trust each
other with nothing. Run by `playbooks/pack_part.yml` alone, for `fundament part ... pack`.

Inputs: `pack_source`, `pack_ssh`, `pack_from`, `pack_to`, `pack_snapshot` (required),
`pack_datasets`, `pack_archive`, `pack_overwrite`, `pack_result`, `pack_again`,
`pack_source_name`, `pack_target_name`.

Traps: the order of `tasks/main.yml` is the safety, every refusal before the first change.
Never `zfs send -w` or `-p`: a raw stream needs the sender's key on the receiver. A target
path on a locked pool is a plain directory of the root pool, so the dataset is proved
mounted, unlocked, encrypted and backing its path first. `-F` only for a dataset
`pack_overwrite` names: it rolls back what was written there. A dataset without a common
snapshot is refused, never destroyed. Any byte written counts as newer, an access time too.
