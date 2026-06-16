def classFactory(iface):
    from .elevation_panel import ElevationPanelPlugin
    return ElevationPanelPlugin(iface)