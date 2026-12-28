from accounts.roles import Role

from .models import QueueAction, QueueState

TERMINAL_STATES = {
    QueueState.CANCELLED,
    QueueState.COMPLETED,
    QueueState.EXPIRED,
    QueueState.FAULT_TERMINATED,
}


def format_duration(started_at, ended_at):
    if not started_at or not ended_at:
        return ""
    minutes = max(0, int((ended_at - started_at).total_seconds())) // 60
    if minutes < 1:
        return "不足 1 分钟"
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours} 小时 {minutes} 分钟"
    if hours:
        return f"{hours} 小时"
    return f"{minutes} 分钟"


def decorate_usage_entry(entry, *, role, visible_building_ids=None, own_student_id=None):
    operations = list(entry.operations.all())
    started_at = None
    ended_at = None
    end_action = ""
    for operation in operations:
        if operation.action == QueueAction.CONFIRM and started_at is None:
            started_at = operation.created_at
        if operation.next_state in TERMINAL_STATES:
            ended_at = operation.created_at
            end_action = operation.get_action_display()
    entry.started_at = started_at
    entry.ended_at = ended_at
    entry.end_action = end_action
    entry.duration = format_duration(started_at, ended_at)

    timeline = []
    for operation in operations:
        if operation.actor_id is None:
            actor_label = "系统"
        elif role == Role.STUDENT:
            actor_label = "本人" if operation.actor_id == own_student_id else "工作人员"
        else:
            actor_label = operation.actor.get_username()
        previous_label = operation.get_previous_state_display() if operation.previous_state else "—"
        transfer_path = ""
        if operation.previous_device_id or operation.next_device_id:
            peers = []
            for peer in (operation.previous_device, operation.next_device):
                if peer is None:
                    continue
                if (
                    role == Role.BUILDING_MANAGER
                    and visible_building_ids is not None
                    and peer.room.building_id not in visible_building_ids
                ):
                    peers.append("其他楼栋设备")
                else:
                    peers.append(f"{peer.asset_tag} · {peer.name}")
            transfer_path = " → ".join(peers)
        timeline.append({
            "created_at": operation.created_at,
            "action_label": operation.get_action_display(),
            "actor_label": actor_label,
            "transition": f"{previous_label} → {operation.get_next_state_display()}",
            "transfer_path": transfer_path,
        })
    entry.timeline = timeline
    return entry
