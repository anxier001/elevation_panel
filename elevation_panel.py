from qgis.PyQt.QtCore import Qt, QCoreApplication, QSettings
from qgis.PyQt.QtWidgets import QDockWidget, QWidget, QHBoxLayout, QComboBox, QLabel, QSizePolicy
from qgis.core import QgsProject, QgsRasterLayer, QgsRaster, QgsCoordinateTransform, QgsPointXY
from qgis.utils import iface

class ElevationPanelPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.dock_widget = None
        self.layer_combo = None
        self.elev_label = None

    def initGui(self):
        self.dock_widget = QDockWidget("海拔", self.iface.mainWindow())
        self.dock_widget.setAllowedAreas(Qt.RightDockWidgetArea | Qt.LeftDockWidgetArea | Qt.TopDockWidgetArea | Qt.BottomDockWidgetArea)
        self.dock_widget.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        
        # 主控件：水平一行，边距和间距
        widget = QWidget()
        layout = QHBoxLayout()
        layout.setContentsMargins(5, 0, 5, 0)
        layout.setSpacing(5)
        
        # 下拉框（选择DEM图层）
        self.layer_combo = QComboBox()
        self.layer_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.layer_combo.setMinimumWidth(50)
        layout.addWidget(self.layer_combo)
        
        # 海拔数值标签（固定宽度80，垂直拉伸，带背景色、黑色边框、圆角）
        self.elev_label = QLabel("---")
        self.elev_label.setAlignment(Qt.AlignCenter)
        self.elev_label.setFixedWidth(80)
        self.elev_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        # ===== 修改点：增加 border-radius: 4px，使海拔框变为圆角矩形 =====
        self.elev_label.setStyleSheet("""
            background-color: rgb(255, 209, 237);
            border: 1px solid black;
            border-radius: 4px;
            padding: 0px;
        """)
        layout.addWidget(self.elev_label)
        
        widget.setLayout(layout)
        self.dock_widget.setWidget(widget)
        
        # 固定窗口高度为40像素
        self.dock_widget.setFixedHeight(40)
        self.dock_widget.setMinimumWidth(180)
        
        # 恢复上次停靠位置（默认左下角）
        settings = QSettings()
        dock_area = settings.value("elevation_panel/dock_area", Qt.BottomDockWidgetArea, type=int)
        floating = settings.value("elevation_panel/floating", False, type=bool)
        if floating:
            self.iface.addDockWidget(Qt.BottomDockWidgetArea, self.dock_widget)
            self.dock_widget.setFloating(True)
            geom = settings.value("elevation_panel/geometry")
            if geom:
                self.dock_widget.restoreGeometry(geom)
        else:
            if dock_area == Qt.LeftDockWidgetArea:
                self.iface.addDockWidget(Qt.LeftDockWidgetArea, self.dock_widget)
            elif dock_area == Qt.TopDockWidgetArea:
                self.iface.addDockWidget(Qt.TopDockWidgetArea, self.dock_widget)
            elif dock_area == Qt.BottomDockWidgetArea:
                self.iface.addDockWidget(Qt.BottomDockWidgetArea, self.dock_widget)
            else:
                self.iface.addDockWidget(Qt.RightDockWidgetArea, self.dock_widget)
        
        # 初始化图层列表
        self.refresh_layer_list()
        QgsProject.instance().layersAdded.connect(self.refresh_layer_list)
        QgsProject.instance().layersRemoved.connect(self.refresh_layer_list)
        self.iface.mapCanvas().xyCoordinates.connect(self.on_mouse_move)

    def unload(self):
        # 保存位置
        settings = QSettings()
        if self.dock_widget.isFloating():
            settings.setValue("elevation_panel/floating", True)
            settings.setValue("elevation_panel/geometry", self.dock_widget.saveGeometry())
        else:
            settings.setValue("elevation_panel/floating", False)
            dock_area = self.iface.mainWindow().dockWidgetArea(self.dock_widget)
            settings.setValue("elevation_panel/dock_area", dock_area)
        
        # 断开信号
        try:
            self.iface.mapCanvas().xyCoordinates.disconnect(self.on_mouse_move)
        except TypeError:
            pass
        if self.dock_widget:
            self.iface.removeDockWidget(self.dock_widget)
            self.dock_widget.deleteLater()
        try:
            QgsProject.instance().layersAdded.disconnect(self.refresh_layer_list)
            QgsProject.instance().layersRemoved.disconnect(self.refresh_layer_list)
        except TypeError:
            pass

    def refresh_layer_list(self):
        self.layer_combo.clear()
        # 添加“停止显示”选项
        self.layer_combo.addItem("⏹ 停止显示海拔", None)
        self.layer_combo.insertSeparator(1)
        # 添加所有 DEM 栅格图层
        for layer in QgsProject.instance().mapLayers().values():
            if isinstance(layer, QgsRasterLayer) and layer.bandCount() >= 1:
                self.layer_combo.addItem(layer.name(), layer.id())
        if self.layer_combo.count() == 2:
            self.layer_combo.addItem("(无DEM图层)", None)

    def get_selected_raster(self):
        layer_id = self.layer_combo.currentData()
        if layer_id is None:
            return None
        layer = QgsProject.instance().mapLayer(layer_id)
        if isinstance(layer, QgsRasterLayer):
            return layer
        return None

    def on_mouse_move(self, point: QgsPointXY):
        raster = self.get_selected_raster()
        if raster is None:
            self.elev_label.setText("无海拔数据")
            return
        
        canvas_crs = self.iface.mapCanvas().mapSettings().destinationCrs()
        raster_crs = raster.crs()
        if raster_crs != canvas_crs:
            try:
                transform = QgsCoordinateTransform(canvas_crs, raster_crs, QgsProject.instance())
                sample_point = transform.transform(point)
            except Exception:
                self.elev_label.setText("转换错误")
                return
        else:
            sample_point = point
        
        ident = raster.dataProvider().identify(sample_point, QgsRaster.IdentifyFormatValue)
        if ident.isValid():
            results = ident.results()
            if results:
                val = list(results.values())[0]
                if val is not None:
                    if isinstance(val, (int, float)) and val < -1000:
                        self.elev_label.setText("无数据")
                    else:
                        self.elev_label.setText(f"{val:.2f}")
                else:
                    self.elev_label.setText("N/A")
            else:
                self.elev_label.setText("无数据")
        else:
            self.elev_label.setText("超出范围")

    def tr(self, message):
        return QCoreApplication.translate("ElevationPanel", message)