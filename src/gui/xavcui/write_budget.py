"""Allocation estimates only: no filesystem calls or space reservation."""

from dataclasses import dataclass


def _clusters(cluster, slack):
    if (type(cluster) is not int or not 512 <= cluster <= 32 << 20
            or cluster & (cluster - 1) or type(slack) is not int or slack < 1):
        raise ValueError("invalid allocation geometry or directory slack")


def _costs(sizes, count, cluster):
    if (type(sizes) is not tuple or len(sizes) != count
            or any(type(n) is not int or not 0 < n < 1 << 64 for n in sizes)):
        raise ValueError("invalid transaction artifact sizes")
    return tuple(((n + cluster - 1) // cluster) * cluster for n in sizes)


@dataclass(frozen=True)
class AllocationBudget:
    cluster: int
    media: tuple[int, int, int]
    stages: tuple[int, int]
    backups: tuple[int, int]
    directory: int

    def remaining(self, media_done=0, stages_done=0, replacements_done=0):
        counts = media_done, stages_done, replacements_done
        if (any(type(n) is not int for n in counts) or not 0 <= media_done <= 3
                or not 0 <= replacements_done <= stages_done <= 2
                or (stages_done and media_done != 3)):
            raise ValueError("invalid allocation progress")
        return (sum(self.media[media_done:]) + sum(self.stages[stages_done:])
                + sum(self.backups[replacements_done:]) + self.directory)


def target_budget(media, stages, originals, cluster, *, directory_clusters):
    """Price each future file separately and retain headroom for old catalogs."""
    _clusters(cluster, directory_clusters)
    return AllocationBudget(cluster, _costs(media, 3, cluster), _costs(stages, 2, cluster),
                            _costs(originals, 2, cluster), directory_clusters * cluster)


def host_backup_budget(originals, cluster, *, directory_clusters, control_sizes=()):
    """Return local old-catalog costs and separate control/directory headroom."""
    _clusters(cluster, directory_clusters)
    if type(control_sizes) is not tuple:
        raise ValueError("invalid host control artifact sizes")
    controls = _costs(control_sizes, len(control_sizes), cluster)
    return _costs(originals, 2, cluster), sum(controls) + directory_clusters * cluster
