import torch


def should_fallback_to_cpu_for_complex_ops(device):
    return False


def autocast_disabled(device):
    return torch.autocast(device_type=device.type, enabled=False)
