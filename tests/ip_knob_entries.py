"""Select IP commands from the same flat knob list as the constructor."""


def entry(section, ip, component=None):
    return next(knob for knob in section['knobs'] if knob['match_at'] == ip
                and (component is None or knob.get('component') == component))


def ips(section):
    return list(dict.fromkeys(knob['match_at'] for knob in section['knobs']))
