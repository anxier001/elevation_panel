from qgis.PyQt.QtCore import Qt, QCoreApplication, QSettings, QEvent, QObject
from qgis.PyQt.QtWidgets import QDockWidget, QWidget, QHBoxLayout, QComboBox, QLabel, QSizePolicy
from qgis.core import QgsProject, QgsRasterLayer, QgsRaster, QgsCoordinateTransform, QgsPointXY
from qgis.utils import iface

class ElevationPanelPlugin(QObject):  # 继承 QObject 以支持事件过滤器
    def __init__(self, iface):
        super().__init__()  # 必须调用父类构造器
        self.iface = iface
        self.dock_widget = None
        self.layer_combo = None
        self.band_combo = None
        self.elev_label = None
        self.canvas = None  # 将在 initGui 中赋值
        
        self.style_stop = """
            background-color: rgb(255, 209, 237);
            border: 1px solid rgb(153, 153, 153);
            border-radius: 3px;
            padding: 0px;
        """
        self.style_dem = """
            background-color: rgb(185, 245, 178);
            border: 1px solid rgb(153, 153, 153);
            border-radius: 3px;
            padding: 0px;
        """

    def initGui(self):
        self.dock_widget = QDockWidget("海拔", self.iface.mainWindow())
        self.dock_widget.setAllowedAreas(Qt.RightDockWidgetArea | Qt.LeftDockWidgetArea | Qt.TopDockWidgetArea | Qt.BottomDockWidgetArea)
        self.dock_widget.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        
        widget = QWidget()
        layout = QHBoxLayout()
        layout.setContentsMargins(5, 0, 5, 0)
        layout.setSpacing(5)
        
        self.layer_combo = QComboBox()
        self.layer_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.layer_combo.setMinimumWidth(50)
        self.layer_combo.currentIndexChanged.connect(self.on_layer_changed)
        layout.addWidget(self.layer_combo)
        
        self.band_combo = QComboBox()
        self.band_combo.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.band_combo.setFixedWidth(50)
        self.band_combo.setEnabled(False)
        layout.addWidget(self.band_combo)
        
        self.elev_label = QLabel("---")
        self.elev_label.setAlignment(Qt.AlignCenter)
        self.elev_label.setFixedWidth(50)
        self.elev_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.elev_label.setStyleSheet(self.style_stop)
        layout.addWidget(self.elev_label)
        
        widget.setLayout(layout)
        self.dock_widget.setWidget(widget)
        self.dock_widget.setFixedHeight(40)
        self.dock_widget.setMinimumWidth(180)
        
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
        
        # 获取画布并安装事件过滤器
        self.canvas = self.iface.mapCanvas()
        self.canvas.installEventFilter(self)  # 现在 self 是 QObject，可以接受
        
        self.refresh_layer_list(block_signal=True)
        
        saved_name = settings.value("elevation_panel/selected_layer_name", "", type=str)
        found = False
        if saved_name:
            for i in range(self.layer_combo.count()):
                layer_id = self.layer_combo.itemData(i)
                if layer_id:
                    layer = QgsProject.instance().mapLayer(layer_id)
                    if layer and layer.name() == saved_name:
                        self.layer_combo.setCurrentIndex(i)
                        found = True
                        break
        if not found:
            self.layer_combo.setCurrentIndex(0)
        
        self.update_band_list()
        self.update_label_state()
        
        QgsProject.instance().layersAdded.connect(lambda: self.refresh_layer_list(block_signal=True))
        QgsProject.instance().layersRemoved.connect(lambda: self.refresh_layer_list(block_signal=True))
        self.canvas.xyCoordinates.connect(self.on_mouse_move)

    def eventFilter(self, obj, event):
        if obj == self.canvas and event.type() == QEvent.Leave:
            self.reset_label_to_placeholder()
        return super().eventFilter(obj, event)

    def reset_label_to_placeholder(self):
        raster = self.get_selected_raster()
        if raster is not None:
            self.set_label_state("---", True)
        else:
            self.set_label_state("已停止", False)

    def unload(self):
        settings = QSettings()
        if self.dock_widget.isFloating():
            settings.setValue("elevation_panel/floating", True)
            settings.setValue("elevation_panel/geometry", self.dock_widget.saveGeometry())
        else:
            settings.setValue("elevation_panel/floating", False)
            dock_area = self.iface.mainWindow().dockWidgetArea(self.dock_widget)
            settings.setValue("elevation_panel/dock_area", dock_area)
        
        # 移除事件过滤器
        if self.canvas:
            self.canvas.removeEventFilter(self)
        try:
            self.canvas.xyCoordinates.disconnect(self.on_mouse_move)
        except TypeError:
            pass
        if self.dock_widget:
            self.iface.removeDockWidget(self.dock_widget)
            self.dock_widget.deleteLater()
        try:
            QgsProject.instance().layersAdded.disconnect()
            QgsProject.instance().layersRemoved.disconnect()
        except TypeError:
            pass

    def set_label_state(self, text, is_dem):
        self.elev_label.setText(text)
        if is_dem:
            self.elev_label.setStyleSheet(self.style_dem)
        else:
            self.elev_label.setStyleSheet(self.style_stop)

    def update_label_state(self):
        raster = self.get_selected_raster()
        if raster is not None:
            self.set_label_state("---", True)
            self.band_combo.setEnabled(True)
        else:
            self.set_label_state("已停止", False)
            self.band_combo.setEnabled(False)
            self.band_combo.clear()

    def update_band_list(self):
        raster = self.get_selected_raster()
        self.band_combo.blockSignals(True)
        self.band_combo.clear()
        if raster is not None and isinstance(raster, QgsRasterLayer):
            band_count = raster.bandCount()
            for i in range(1, band_count + 1):
                band_name = raster.bandName(i)
                if not band_name:
                    band_name = f"波段{i}"
                self.band_combo.addItem(band_name, i)
            settings = QSettings()
            key = f"elevation_panel/band_{raster.id()}"
            saved_band = settings.value(key, 1, type=int)
            index = self.band_combo.findData(saved_band)
            if index >= 0:
                self.band_combo.setCurrentIndex(index)
            else:
                self.band_combo.setCurrentIndex(0)
            self.band_combo.setEnabled(True)
        else:
            self.band_combo.setEnabled(False)
        self.band_combo.blockSignals(False)

    def refresh_layer_list(self, block_signal=False):
        if block_signal:
            self.layer_combo.blockSignals(True)
        
        self.layer_combo.clear()
        self.layer_combo.addItem("⏹ 停止显示海拔", None)
        self.layer_combo.insertSeparator(1)
        
        for layer in QgsProject.instance().mapLayers().values():
            if isinstance(layer, QgsRasterLayer) and layer.bandCount() >= 1:
                dp = layer.dataProvider()
                if dp is None:
                    continue
                data_type = dp.dataType(1)
                if data_type == 0:  # Unknown
                    continue
                if dp.xSize() > 0 and dp.ySize() > 0:
                    self.layer_combo.addItem(layer.name(), layer.id())
        
        if self.layer_combo.count() == 2:
            self.layer_combo.addItem("(无DEM图层)", None)
        
        if block_signal:
            self.layer_combo.blockSignals(False)
            
            settings = QSettings()
            saved_name = settings.value("elevation_panel/selected_layer_name", "", type=str)
            found = False
            if saved_name:
                for i in range(self.layer_combo.count()):
                    layer_id = self.layer_combo.itemData(i)
                    if layer_id:
                        layer = QgsProject.instance().mapLayer(layer_id)
                        if layer and layer.name() == saved_name:
                            self.layer_combo.setCurrentIndex(i)
                            found = True
                            break
            
            if found:
                self.on_layer_changed()
            else:
                self.layer_combo.setCurrentIndex(0)
                self.update_band_list()
                self.update_label_state()

    def get_selected_raster(self):
        layer_id = self.layer_combo.currentData()
        if layer_id is None:
            return None
        layer = QgsProject.instance().mapLayer(layer_id)
        if isinstance(layer, QgsRasterLayer):
            return layer
        return None

    def on_layer_changed(self):
        settings = QSettings()
        raster = self.get_selected_raster()
        if raster:
            settings.setValue("elevation_panel/selected_layer_name", raster.name())
        else:
            settings.setValue("elevation_panel/selected_layer_name", "")
        self.update_band_list()
        self.update_label_state()

    def on_mouse_move(self, point: QgsPointXY):
        raster = self.get_selected_raster()
        if raster is None:
            self.set_label_state("已停止", False)
            return
        
        band = self.band_combo.currentData()
        if band is None:
            band = 1
        
        canvas_crs = self.iface.mapCanvas().mapSettings().destinationCrs()
        raster_crs = raster.crs()
        if raster_crs != canvas_crs:
            try:
                transform = QgsCoordinateTransform(canvas_crs, raster_crs, QgsProject.instance())
                sample_point = transform.transform(point)
            except Exception:
                self.set_label_state("转换错误", True)
                return
        else:
            sample_point = point
        
        ident = raster.dataProvider().identify(sample_point, QgsRaster.IdentifyFormatValue)
        if ident.isValid():
            results = ident.results()
            if results:
                val = results.get(band)
                if val is not None:
                    if isinstance(val, (int, float)) and val < -1000:
                        self.set_label_state("无数据", True)
                    else:
                        self.set_label_state(f"{val:.2f}", True)
                else:
                    self.set_label_state("N/A", True)
            else:
                self.set_label_state("无数据", True)
        else:
            self.set_label_state("超出范围", True)

    def tr(self, message):
        return QCoreApplication.translate("ElevationPanel", message)