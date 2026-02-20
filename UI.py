import sys
import signal
import pyqtgraph as pg # type: ignore

from pyqtgraph import QtGui, QtCore 
from PyQt5 import QtWidgets 
from AWGWaveForms import WaveFormProfile, WaveFormHandler, AOMFACTOR
from AWGWaveForms import FREQUENCY_PROFILES, AMPLITUDE_PROFILES, PHASE_PROFILES

#####################
### PLOTTING PENS ###
#####################

plotLinePen = pg.mkPen({'color': '#000', 'width': 2})
fitLinePen = pg.mkPen({'color': '#f00', 'width': 1})
greenLinePen = pg.mkPen({'color': '#0f0', 'width': 1})
greenDashLinePen = pg.mkPen({'color': '#0f0', 'width': 1, 'style':QtCore.Qt.DashLine})


###################
### UI ELEMENTS ###
###################


class Label(QtWidgets.QLabel):
    """A generic QT Label for UI elements"""

    def __init__(self, params, fontsize=20, color=None):
        super(Label, self).__init__(params)

        if color:
            self.setStyleSheet("color: %s"%color)
        self.setFontSize(fontsize)

    def setFontSize(self, size):
        font = QtGui.QFont()
        font.setPixelSize(size)
        self.setFont(font)



class Button(QtWidgets.QPushButton):
    """A generic push-button"""

    def __init__(self, params, color=None):
        super(Button, self).__init__(params)

        font = QtGui.QFont()
        font.setPixelSize(18)
        self.setFont(font)
        if color is not None:
            self.setStyleSheet('background-color: '+color)


    def place(self, layout, y, x, dy=1, dx=1):
        """Pass a UI element's layout and coordinates to place a button"""
        self.setFixedWidth(200)
        layout.addWidget(self, y, x, dy, dx)



    ###############################
    # Individual profile selector #
    ###############################

class ProfileSelector(QtWidgets.QWidget):
    """A widget to select the parameters of a waveform profile.

    Includes a label, drop down menu to select profile and an argument table."""

    profileUpdated = QtCore.pyqtSignal(str)

    def __init__(self, label):
        super(ProfileSelector, self).__init__()

        self.label = label
        self.init_ui()


    def init_ui(self):

        self.layout = QtWidgets.QGridLayout(self)

        self.qLabel = Label(self.label + " profile", 16)
        self.menu = QtWidgets.QComboBox()
        self.table = QtWidgets.QTableWidget()

        self.table.cellChanged.connect(self.cellChanged)

        self.layout.addWidget(self.qLabel, 0, 0)
        self.layout.addWidget(self.menu, 0, 1)
        self.layout.addWidget(self.table, 1, 0, 1, 2)
        self.table.setColumnCount(2)
        self.table.setHorizontalHeaderLabels(["Parameter", "Value"])

        self.menu.currentTextChanged.connect(self.selectProfile)


    def selectProfile(self, profile):
        """Update profile table with list of parameters and default values

        Parameters:
        -----------
        profile : string
            Name of waveform profile
        """

        if profile != 'None':
            wfh = WaveFormHandler()
            args = wfh.getWaveFormArguments(WaveFormProfile, profile)
            self.updateTableArgs(args)
        else:
            # Clear table if no profile is selected #
            self.updateTableArgs({})


    def updateTableArgs(self, argDict):
        """Transfer an argument dictionary into the profile selector"""

        args = argDict.items()
        self.table.setRowCount(len(args))
        for i, a in enumerate(args):
            self.table.setItem(i, 0, QtWidgets.QTableWidgetItem(str(a[0])))
            self.table.setItem(i, 1, QtWidgets.QTableWidgetItem(str(a[1])))


    def cellChanged(self, row, col):
        """Emit a PyQT signal on every change of a cell"""
        if col == 0:
            pass
        else:
            self.validateCell(row, col)
        self.profileUpdated.emit(self.label)


    def validateCell(self, row, col=1):
        """Allow cells to contain only float values or 'None'"""

        currentText = self.table.item(row, col).text()
        if currentText != 'None':
            try:
                floatVal = float(currentText)
                newValue = floatVal
                self.table.cellChanged.disconnect()
                self.table.item(row, col).setText("%g" %newValue)
                self.table.cellChanged.connect(self.cellChanged)
            except:
                self.table.cellChanged.disconnect()
                self.table.item(row, col).setText('')
                self.table.cellChanged.connect(self.cellChanged)


    def getArguments(self):
        """Returns a dictionary of parameters and values from table"""

        argDict = {}

        for n in range(self.table.rowCount()):
            try:
                parameter = self.table.item(n, 0).text()
            except AttributeError:
                parameter = ''

            try:
                valueText = self.table.item(n, 1).text()
            except AttributeError:
                valueText = ''

            if valueText == '':
                value = None
            elif valueText == 'None':
                value = None
            else:
                value = float(valueText)
            argDict[parameter] = value

        return argDict



    ###################
    # Profile manager #
    ###################

class ProfileManager(QtWidgets.QWidget):
    """A collection of profile tables for frequency, amplitude and phase"""

    def __init__(self):
        super(ProfileManager, self).__init__()

        self.setupArgDicts()
        self.init_ui()
        self.setupProfileMenus()


    def init_ui(self):

        self.layout = QtWidgets.QGridLayout(self)

        self.addWaveFormNumberSelector(num_waveforms=1)

        self.frequencyProfileSelector = ProfileSelector("Frequency")
        self.amplitudeProfileSelector = ProfileSelector("Amplitude")
        self.phaseProfileSelector = ProfileSelector("Phase")

        self.monitor_params(self.frequencyProfileSelector)
        self.monitor_params(self.amplitudeProfileSelector)
        self.monitor_params(self.phaseProfileSelector)

        self.waveFormNumberSelector.currentIndexChanged.connect(self.updateTables)

        self.waveFormUploadButton = Button("Upload")

        self.layout.addWidget(Label("Waveform", 16), 0, 0)
        self.layout.addWidget(self.waveFormNumberSelector, 0, 1)
        self.layout.addWidget(self.frequencyProfileSelector, 1, 0, 1, 2)
        self.layout.addWidget(self.amplitudeProfileSelector, 2, 0, 1, 2)
        self.layout.addWidget(self.phaseProfileSelector, 3, 0, 1, 2)

        self.layout.addWidget(self.waveFormUploadButton, 4, 0)


    def addWaveFormNumberSelector(self, num_waveforms):
        """
        A drop-down menu to choose which memory segment to address

        Parameters :
        ------------
        num_waveforms : integer
            How many possible number of waveforms
        """

        self.waveFormNumberSelector = QtWidgets.QComboBox()
        self.waveFormNumberSelector.addItems([str(i+1) for i in range(num_waveforms)])
        self.waveFormNumberSelector.setCurrentIndex(0)


    def updateWaveFormNumberSelector(self, newNumber):
        """
        Change the menu entries of the waveform number selector

        Parameters:
        -----------
        newNumber : integer
            New number of entries
        """

        length = self.waveFormNumberSelector.count()

        if newNumber == length:
            pass
        elif newNumber < length:
            for i in range(length-1, newNumber-1, -1):
                self.waveFormNumberSelector.removeItem(i)
        else:
            for i in range(length, newNumber, 1):
                self.waveFormNumberSelector.addItem(str(i+1))


    def setupProfileMenus(self):
        """Populate profile selector menus with corresponding profile names"""

        wfh = WaveFormHandler()
        selectors = [self.frequencyProfileSelector,
                     self.amplitudeProfileSelector,
                     self.phaseProfileSelector]
        profiles = [FREQUENCY_PROFILES, AMPLITUDE_PROFILES, PHASE_PROFILES]

        for i, selector in enumerate(selectors):
            selector.menu.addItem('None')
            for n in wfh.profileNames:
                if n in profiles[i]:
                    selector.menu.addItem(n)


    def setupArgDicts(self):
        self.profilesFreq = [None, None, None]
        self.profilesAmp = [None, None, None]
        self.profilesPhase = [None, None, None]

        self.argDictsFreq = [{}, {}, {}]
        self.argDictsAmp = [{}, {}, {}]
        self.argDictsPhase = [{}, {}, {}]


    def parameterChanged(self, label):
        number = int(self.waveFormNumberSelector.currentText())
        if label == "Frequency":
            self.argDictsFreq[number-1] = self.frequencyProfileSelector.getArguments()
            self.profilesFreq[number-1] = self.frequencyProfileSelector.menu.currentText()
        elif label == "Amplitude":
            self.argDictsAmp[number-1] = self.amplitudeProfileSelector.getArguments()
            self.profilesAmp[number-1] = self.amplitudeProfileSelector.menu.currentText()
        elif label == "Phase":
            self.argDictsPhase[number-1] = self.phaseProfileSelector.getArguments()
            self.profilesPhase[number-1] = self.phaseProfileSelector.menu.currentText()


    def monitor(self, profileDisplay):
        profileDisplay.waveFormNumberUpdated.connect(self.updateWaveFormNumberSelector)

    def monitor_params(self, profileSelector):
        profileSelector.profileUpdated.connect(self.parameterChanged)

    def getWaveFormNumber(self):
        return self.waveFormNumberSelector.currentIndex() + 1

    def setMenuText(self, menu, name):
        if name == None:
            text = 'None'
        else:
            text = name
        index = menu.findText(text, QtCore.Qt.MatchFixedString)
        menu.setCurrentIndex(index)


    def updateTables(self, index):
        """Once the waveform number is changed, update the tables to previous waveform choices"""

        selectors = [self.frequencyProfileSelector,
                     self.amplitudeProfileSelector,
                     self.phaseProfileSelector]
        argDicts = [self.argDictsFreq, self.argDictsAmp, self.argDictsPhase]
        profiles = [self.profilesFreq, self.profilesAmp, self.profilesPhase]

        for i in range(len(selectors)):
            selectors[i].profileUpdated.disconnect()
            selectors[i].updateTableArgs(argDicts[i][index])
            selectors[i].profileUpdated.connect(self.parameterChanged)

            selectors[i].menu.currentTextChanged.disconnect()
            self.setMenuText(selectors[i].menu, profiles[i][index])
            selectors[i].menu.currentTextChanged.connect(selectors[i].selectProfile)



class ProfileDisplay(QtWidgets.QWidget):
    waveFormNumberUpdated = QtCore.pyqtSignal(int)

    def __init__(self):
        super(ProfileDisplay, self).__init__()

        self.frequencyPlot, self.frequencyPlotData = {}, {}
        self.amplitudePlot, self.amplitudePlotData = {}, {}
        self.phasePlot, self.phasePlotData = {}, {}

        self.init_ui()


    def init_ui(self):

        self.layout = QtWidgets.QGridLayout(self)

        self.makeColumnNumberSelector()

        self.numColumnSelector1.clicked.connect(self.updateColumnNumber)
        self.numColumnSelector2.clicked.connect(self.updateColumnNumber)
        self.numColumnSelector3.clicked.connect(self.updateColumnNumber)

        self.view = pg.GraphicsView()
        self.gLayout = pg.GraphicsLayout()
        self.view.setCentralItem(self.gLayout)
        self.addPlotGrid(num_waveforms=1)

        self.gLayout.setSpacing(0)
        self.gLayout.setContentsMargins(0, 0, 0, 0)

        self.layout.addWidget(Label("Number of waveforms:", 16), 0, 0)
        self.layout.addWidget(self.numColumnSelector1, 0, 1)
        self.layout.addWidget(self.numColumnSelector2, 0, 2)
        self.layout.addWidget(self.numColumnSelector3, 0, 3)
        self.layout.addWidget(self.view, 1, 0, 1, 5)

        # self.updatePlotGrid(2)
        # self.deletePlotColumn(1)
        # self.deletePlotColumn(columnCount=2)


    def makeColumnNumberSelector(self):

        self.numColumnSelector1 = QtWidgets.QRadioButton("1")
        self.numColumnSelector2 = QtWidgets.QRadioButton("2")
        self.numColumnSelector3 = QtWidgets.QRadioButton("3")
        self.numColumnSelector1.setChecked(True)


    def getColumnNumber(self):

        if self.numColumnSelector1.isChecked():
            return 1
        elif self.numColumnSelector2.isChecked():
            return 2
        elif self.numColumnSelector3.isChecked():
            return 3


    def updateColumnNumber(self):

        columnNumber = self.getColumnNumber()
        self.updatePlotGrid(columnNumber)


    def addPlot(self, layoutObj, y, x, title="", bottomLabel="Time (us)", leftLabel="Signal (mV)"):

        plot = layoutObj.addPlot(y, x, title=title)
        plotData = plot.plot([0, 1, 2], [0, 0, 0], pen=plotLinePen)
        plot.setLabel('bottom', bottomLabel)
        plot.setLabel('left', leftLabel, padding=-1)
        # plot.setYRange(0,1, padding=0)
        return plot, plotData


    def addPlotGrid(self, num_waveforms=1):

        for i in range(num_waveforms):
            self.addPlotColumn(i)


    def addPlotColumn(self, column):

        fPlot, fPlotData = self.addPlot(self.gLayout, 0, column,
                                        title="Frequency profile %g"%(column+1),
                                        bottomLabel="Time (us)",
                                        leftLabel="Detuning (MHz)")
        aPlot, aPlotData = self.addPlot(self.gLayout, 1, column,
                                        title="Amplitude profile %g"%(column+1),
                                        bottomLabel="Time (us)",
                                        leftLabel="Amplitude")
        phPlot, phPlotData = self.addPlot(self.gLayout, 2, column,
                                          title="Phase profile %g"%(column+1),
                                          bottomLabel="Time (us)", leftLabel="Phase")

        self.frequencyPlot[column] = fPlot
        self.frequencyPlotData[column] = fPlotData
        self.amplitudePlot[column] = aPlot
        self.amplitudePlotData[column] = aPlotData
        self.phasePlot[column] = phPlot
        self.phasePlotData[column] = phPlotData

        self.amplitudePlot[column].setXLink(self.frequencyPlot[column])
        self.phasePlot[column].setXLink(self.frequencyPlot[column])
        if column > 0:
            self.frequencyPlot[column].setYLink(self.frequencyPlot[0])
            self.amplitudePlot[column].setYLink(self.amplitudePlot[0])
            self.phasePlot[column].setYLink(self.phasePlot[0])


    def deletePlotColumn(self, column):

        self.frequencyPlot[column].deleteLater()
        self.frequencyPlotData[column].deleteLater()
        self.amplitudePlot[column].deleteLater()
        self.amplitudePlotData[column].deleteLater()
        self.phasePlot[column].deleteLater()
        self.phasePlotData[column].deleteLater()
        del self.frequencyPlot[column]
        del self.frequencyPlotData[column]
        del self.amplitudePlot[column]
        del self.amplitudePlotData[column]
        del self.phasePlot[column]
        del self.phasePlotData[column]


    def updatePlotGrid(self, newNumber):
        """Update the number of columns displaying waveform profiles"""

        self.waveFormNumberUpdated.emit(newNumber)

        length = len(self.frequencyPlot)

        if newNumber == length:
            pass
        elif newNumber < length:
            for i in range(length-1, newNumber-1, -1):
                self.deletePlotColumn(i)
        else:
            for i in range(length, newNumber, 1):
                self.addPlotColumn(i)


    def plotWaveForm(self, waveForm, column=0):

        if hasattr(waveForm, 'frequencyProfile'):
            self.frequencyPlotData[column].setData(waveForm.timeGrid,
                                                   1/AOMFACTOR*waveForm.frequencyProfile)
        else:
            self.frequencyPlotData[column].setData(waveForm.timeGrid,
                                                   [0]*len(waveForm.timeGrid))

        if hasattr(waveForm, 'amplitudeProfile'):
            self.amplitudePlotData[column].setData(waveForm.timeGrid,
                                                   waveForm.amplitudeProfile)
        else:
            self.amplitudePlotData[column].setData(waveForm.timeGrid,
                                                   [0]*len(waveForm.timeGrid))

        if hasattr(waveForm, 'phaseProfile'):
            self.phasePlotData[column].setData(waveForm.timeGrid,
                                               waveForm.phaseProfile)
        else:
            self.phasePlotData[column].setData(waveForm.timeGrid,
                                               [0]*len(waveForm.timeGrid))


class WaveFormReaderUI(QtWidgets.QWidget):
    """This is an interface to read in waveforms from text files"""

    def __init__(self):
        super(WaveFormReaderUI, self).__init__()

        self.RabiFrequency = 4
        self.light_shift = 0
        self.detuning = 0
        self.num_idle_loops = 1
        self.num_idle_loops_2 = 1
        self.init_ui()


    def init_ui(self):

        self.layout = QtWidgets.QGridLayout()

        self.create_boxes()
        self.format_boxes(font_size=16)
        self.add_boxes()
        self.connect_boxes()
        self.addButtons()
        self.addLabels()

        self.loadButton.clicked.connect(self.showDialog)

        self.setLayout(self.layout)

    def create_boxes(self):

        self.fileNameBox = QtWidgets.QLineEdit()
        self.resonant_rabi_frequency_box = QtWidgets.QLineEdit()
        self.resonant_detuning_box = QtWidgets.QLineEdit()
        self.light_shift_box = QtWidgets.QLineEdit()

        self.resonant_rabi_frequency_box.setText(str(self.RabiFrequency))
        self.resonant_detuning_box.setText(str(self.detuning))
        self.light_shift_box.setText(str(self.light_shift))

        self.num_idle_loops_box = QtWidgets.QLineEdit()
        self.num_idle_loops_box.setText(str(self.num_idle_loops))

        self.num_idle_loops_box_2 = QtWidgets.QLineEdit()
        self.num_idle_loops_box_2.setText(str(self.num_idle_loops_2))


    def format_boxes(self, font_size):

        font = self.fileNameBox.font()
        font.setPointSize(font_size)
        self.fileNameBox.setFont(font)
        for box in [self.resonant_rabi_frequency_box, self.light_shift_box, self.resonant_detuning_box, self.num_idle_loops_box, self.num_idle_loops_box_2]:
            box.setValidator(QtGui.QDoubleValidator())
            box.setMaxLength(6)
            font = box.font()
            font.setPointSize(font_size)
            box.setFont(font)


    def add_boxes(self):

        self.layout.addWidget(self.fileNameBox, 0, 1, 1, 3)
        self.layout.addWidget(self.resonant_rabi_frequency_box, 3, 1, 1, 2)
        self.layout.addWidget(self.light_shift_box, 4, 1, 1, 2)
        self.layout.addWidget(self.resonant_detuning_box, 5, 1, 1, 2)
        self.layout.addWidget(self.num_idle_loops_box, 6, 1, 1, 2)
        self.layout.addWidget(self.num_idle_loops_box_2, 7, 1, 1, 2)


    def connect_boxes(self):
        self.resonant_rabi_frequency_box.textChanged[str].connect(self.set_rabi_frequency)
        self.light_shift_box.textChanged[str].connect(self.set_light_shift)
        self.resonant_detuning_box.textChanged[str].connect(self.set_detuning)
        self.num_idle_loops_box.textChanged[str].connect(self.set_num_idle_loops)
        self.num_idle_loops_box_2.textChanged[str].connect(self.set_num_idle_loops_2)


    def addButtons(self):

        self.loadButton = Button("Load waveform")
        self.loadButton.place(self.layout, 0, 0)

        self.uploadButton = Button("Upload waveform")
        self.uploadButton.place(self.layout, 1, 0)


    def addLabels(self):

        self.layout.addWidget(Label("Resonant Omega", 16), 3, 0)
        self.layout.addWidget(Label("Light shift", 16), 4, 0)
        self.layout.addWidget(Label("Resonant detuning", 16, color="red"), 5, 0)
        self.layout.addWidget(Label("Num idle loops between segments", 16), 6, 0)
        self.layout.addWidget(Label("Num idle loops between segments 2", 16), 7, 0)


    def showDialog(self):

        self.filename = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file', '/home')[0]
        self.fileNameBox.setText(self.filename)


    def set_rabi_frequency(self, text):

        try:
            self.RabiFrequency = float(text)
        except Exception as e:
            print(e)
            self.RabiFrequency = 2.


    def set_light_shift(self, text):

        try:
            self.light_shift = float(text)
        except Exception as e:
            print(e)
            self.light_shift = 0.


    def set_detuning(self, text):

        try:
            self.detuning = float(text)
        except Exception as e:
            print(e)
            self.detuning = 0.

    def set_num_idle_loops(self, text):

        try:
            self.num_idle_loops = float(text)
        except Exception as e:
            print(e)
            self.num_idle_loops = 0.

    def set_num_idle_loops_2(self, text):

        try:
            self.num_idle_loops_2 = float(text)
        except Exception as e:
            print(e)
            self.num_idle_loops_2 = 0.


class NetworkServerUI(QtWidgets.QWidget):

    def __init__(self):
        super(NetworkServerUI, self).__init__()

        self.numRemoteCommands = 0
        self.init_ui()

    def init_ui(self):

        self.setFixedWidth(220)

        self.layout = QtWidgets.QVBoxLayout(self)

        titleLabel = Label("Network status")
        titleLabel.setStyleSheet("text-decoration:underline")

        self.networkAddressLabel = Label("Address:")
        self.networkPortLabel = Label("Port:")
        self.serverStatus = Label("")
        self.updateServerStatus(working=False)

        self.logBox = QtWidgets.QTextEdit()
        self.logBox.setReadOnly(True)
        self.logBox.setFixedWidth(180)


        self.layout.addWidget(titleLabel)
        self.layout.addWidget(self.networkAddressLabel)
        self.layout.addWidget(self.networkPortLabel)
        self.layout.addWidget(self.serverStatus)
        self.layout.addWidget(self.logBox)


    def setNetworkAddress(self, ip):

        self.networkAddressLabel.setText("Addr: %s" %ip)


    def setNetworkPort(self, port):

        self.networkPortLabel.setText("Port: %s" %port)


    def updateServerStatus(self, working):

        if working:
            self.serverStatus.setText("Running")
            self.serverStatus.setStyleSheet('color: green')
        else:
            self.serverStatus.setText("Stopped")
            self.serverStatus.setStyleSheet('color: red')


    def displayMessage(self, string):
        """Print message in log box"""

        self.logBox.setText(string)


    def displayReceivedCommand(self, command):

        self.logBox.setStyleSheet("background-color: rgb(255, 255, 255);")
        self.numRemoteCommands += 1

        message = "Command %d:\n%s"%(self.numRemoteCommands, command)
        self.displayMessage(message)



class CalibrationUI(QtWidgets.QWidget):

    def __init__(self):
        super(CalibrationUI, self).__init__()

        self.Average = 1


    def initAmplitudeUI(self):

        layout = QtWidgets.QGridLayout()

        self.squarePulsePlot, self.squarePulsePlotData, self.square_pulse_fit_data,\
            self.rampPlot, self.rampPlotData, self.rampFitData = self.addPlotDisplay(layout, 0, 0, 15, 4)

        self.addAverageProgressBar(layout, 0, 4, 1, 1)
        self.addAverageSelector(layout, 1, 4, 1, 2)

        self.scopeButton = Button("Setup scope")
        self.waveButton = Button("Setup sequence")
        self.squareButton = Button("Get square pulse")
        self.rampButton = Button("Get ramp")
        self.correctButton = Button("Correct ramp")
        self.correctedRampButton = Button("Get corrected ramp")
        self.resetButton = Button("Reset calibration", color="red")
        self.refreshButton = Button("Refresh sequence", color="green")
        self.everythingButton = Button("Run full calibration")

        self.scopeButton.place(layout, 2, 4, 1, 2)
        self.waveButton.place(layout, 3, 4, 1, 2)
        self.squareButton.place(layout, 4, 4, 1, 2)
        self.rampButton.place(layout, 5, 4, 1, 2)
        self.correctButton.place(layout, 6, 4, 1, 2)
        self.correctedRampButton.place(layout, 7, 4, 1, 2)
        self.resetButton.place(layout, 8, 4, 1, 2)
        self.refreshButton.place(layout, 9, 4, 1, 2)
        self.everythingButton.place(layout, 10, 4, 1, 2)

        layout.addWidget(Label('1) ALWAYS "Refresh sequence"\nafter calibration', 22, color="red"), 11, 4, 1, 2)
        layout.addWidget(Label('2) NEVER "Reset calibration"\nwithout immediately calibrating again', 22, color="red"), 12, 4, 1, 2)

        self.setLayout(layout)


    def initFrequencyUI(self):

        layout = QtWidgets.QGridLayout()

        self.squarePulsePlot, self.squarePulsePlotData, self.square_pulse_fit_data,\
            self.sweepPlot, self.sweepPlotData, self.sweepFitData = self.addPlotDisplay(layout, 0, 0, 15, 4)

        self.addAverageProgressBar(layout, 0, 4, 1, 1)
        self.addAverageSelector(layout, 1, 4, 1, 2)

        self.scopeButton = Button("Setup scope")
        self.waveButton = Button("Setup sequence")
        self.squareButton = Button("Get square pulse")
        self.sweepButton = Button("Get frequency sweep")
        self.correctButton = Button("Correct sweep")
        self.correctedSweepButton = Button("Get corrected sweep")
        self.resetButton = Button("Reset calibration", color="red")
        self.refreshButton = Button("Refresh sequence", color="green")
        self.everythingButton = Button("Run full calibration")

        self.scopeButton.place(layout, 2, 4, 1, 2)
        self.waveButton.place(layout, 3, 4, 1, 2)
        self.squareButton.place(layout, 4, 4, 1, 2)
        self.sweepButton.place(layout, 5, 4, 1, 2)
        self.correctButton.place(layout, 6, 4, 1, 2)
        self.correctedSweepButton.place(layout, 7, 4, 1, 2)
        self.resetButton.place(layout, 8, 4, 1, 2)
        self.refreshButton.place(layout, 9, 4, 1, 2)
        self.everythingButton.place(layout, 10, 4, 1, 2)

        layout.addWidget(Label('1) ALWAYS "Refresh sequence"\nafter calibration', 21, color="red"), 11, 4, 1, 2)
        layout.addWidget(Label('2) ALWAYS "Reset calibration"\nbefore calibrating frequency', 21, color="red"), 12, 4, 1, 2)
        layout.addWidget(Label('3) NEVER "Reset calibration"\nwithout immediately calibrating again', 21, color="red"), 13, 4, 1, 2)

        self.setLayout(layout)


    def addAverageProgressBar(self, layout, y, x, dy=1, dx=1):
        """Progress bar to show the progress in aquiring an average pulse
        from the Rigol scope"""

        self.progressBar = QtWidgets.QProgressBar()
        self.progressBar.setRange(0, self.Average)
        self.progressBar.setGeometry(30, 40, 200, 25)

        # self.step = 0
        layout.addWidget(self.progressBar, y, x, dy, dx)


    def addAverageSelector(self, layout, y, x, dy=1, dx=1):
        """An integer entry field where you specify the number of acquisitions
        to average"""

        self.Average = 1

        self.averageSelectorLabel = Label("Number of averages", 20)

        self.averageSelectorBox = QtWidgets.QLineEdit()
        self.averageSelectorBox.setText(str(self.Average))
        self.averageSelectorBox.setValidator(QtGui.QIntValidator())
        self.averageSelectorBox.setMaxLength(5)
        font = self.averageSelectorBox.font()
        font.setPointSize(16)
        self.averageSelectorBox.setFont(font)

        self.averageSelectorBox.textChanged[str].connect(self.setAverage)

        layout.addWidget(self.averageSelectorLabel, y, x, dy, 1)
        layout.addWidget(self.averageSelectorBox, y, x+1, dy, 1)


    def addPlot(self, layout, y, x, dy=1, dx=1, title="", bottomLabel="Time (us)", leftLabel="Signal (mV)"):

        plot = pg.PlotWidget(title=title)
        plotData = plot.plot([1, 2, 3], [0, 0, 0], pen=plotLinePen)
        fitData = plot.plot([], [], pen=fitLinePen)
        plot.setLabel('bottom', bottomLabel)
        plot.setLabel('left', leftLabel)

        layout.addWidget(plot, y, x, dy, dx)
        return plot, plotData, fitData


    def addPlotDisplay(self, layout, y, x, dy=1, dx=1, plotType="Ramp"):

        # plotType is merely the label of the second plot
        local_widget = QtWidgets.QWidget()
        local_layout = QtWidgets.QGridLayout()

        plot1, plotData1, fitData1 =\
                self.addPlot(local_layout, 0, 0, title="Square pulse scope trace")

        plot2, plotData2, fitData2 =\
                self.addPlot(local_layout, 1, 0, title="%s scope trace"%(plotType))

        local_widget.setLayout(local_layout)

        layout.addWidget(local_widget, y, x, dy, dx)
        return plot1, plotData1, fitData1, plot2, plotData2, fitData2


    def setAverage(self, text):

        try:
            self.Average = int(text)
        except Exception as e:
            print(e)
            self.Average = 1
        self.progressBar.setRange(0, self.Average)


    def updateProgressBar(self, i):

        if i >= self.Average:
            self.progressBar.reset()
            return

        self.progressBar.setValue(i)



class ScopeConfigUI(QtWidgets.QWidget):

    def __init__(self):
        super(ScopeConfigUI, self).__init__()

        self.init_ui()


    def init_ui(self):

        layout = QtWidgets.QGridLayout()

        self.channelScaleSelector = QtWidgets.QComboBox()
        self.channelOffsetSelector = QtWidgets.QComboBox()

        self.scales = {'1 mV': 0.001,
                       '2 mV': 0.002,
                       '5 mV': 0.005,
                       '10 mV': 0.01,
                       '20 mV': 0.02,
                       '50 mV': 0.05,
                       '100 mV': 0.1,
                       '200 mV': 0.2,
                       '500 mV': 0.5,
                       '1 V': 1.,
                       '2 V': 2.,
                       '5 V': 5.,
                       '10 V': 10.}

        self.channelScaleSelector.addItems(self.scales.keys())
        self.channelScaleSelector.setCurrentIndex(list(self.scales).index('500 mV'))

        layout.addWidget(Label("Channel scale", 16), 0, 0)
        layout.addWidget(self.channelScaleSelector, 0, 1)

        self.setLayout(layout)


    def scaleChange(self):

        return self.scales[self.channelScaleSelector.currentText()]



###########################
### MAIN USER INTERFACE ###
###########################


class MainUI(QtWidgets.QMainWindow):

    def __init__(self, atom_type):
        super(MainUI, self).__init__()

        self.init_ui()
        self.atom_type = atom_type
        self.addTitle(self.atom_type)
        self.initTabs()
        self.show()


    def init_ui(self):

        backgroundColor = '#eee'

        self.setGeometry(600, 100, 1200, 1000)

        p = self.palette()
        p.setColor(self.backgroundRole(), QtGui.QColor(backgroundColor))
        self.setPalette(p)

        self.widget = QtWidgets.QWidget(self)
        self.setCentralWidget(self.widget)

        self.layout = QtWidgets.QGridLayout()
        self.widget.setLayout(self.layout)

        self.setAutoFillBackground(True)

        pg.setConfigOption('background', backgroundColor)
        pg.setConfigOption('foreground', '#000')


    def addTitle(self, atom_type):
        """GUI pane title"""

        label = Label(f"{atom_type} Blue AOM Controller", fontsize=40)
        label.setAlignment(QtCore.Qt.AlignCenter)
        self.layout.addWidget(label, 0, 0, 1, 2)


    def initTabs(self):
        """Initialise tabs"""

        self.tabs = QtWidgets.QTabWidget()
        self.initTab1()
        self.initTab2()
        self.initTab3()
        self.layout.addWidget(self.tabs, 1, 0)


    def initTab1(self):
        """Lay out the first tab"""

        self.tab1 = QtWidgets.QWidget()
        self.tabs.addTab(self.tab1, "AWG Profiles")

        self.tab1.layout = QtWidgets.QGridLayout()
        self.tab1.setLayout(self.tab1.layout)

        self.profileManager = self.addUIObject(ProfileManager(), self.tab1, 0, 0, 2, 1)
        self.profileDisplay = self.addUIObject(ProfileDisplay(), self.tab1, 0, 1, 2, 1)
        self.waveFormReader = self.addUIObject(WaveFormReaderUI(), self.tab1, 0, 3, 1, 1)
        self.networkServerUI = self.addUIObject(NetworkServerUI(), self.tab1, 1, 3, 1, 1)
        self.microwave_pulse_ui = self.addUIObject(MicrowavePulseUI(), self.tab1, 3, 0, 2, 1)

        self.profileManager.monitor(self.profileDisplay)
        self.microwave_pulse_ui.monitor(self.profileDisplay)

        self.triggerButton = Button("TriggerAWG")
        self.triggerButton.place(self.tab1.layout, 3, 3, 1, 1)
        self.refreshButton = Button("Refresh sequence")
        self.refreshButton.place(self.tab1.layout, 4, 3, 1, 1)


    def initTab2(self):
        """Lay out the second tab"""

        self.tab2 = QtWidgets.QWidget()
        self.tabs.addTab(self.tab2, "Amplitude calibration")

        self.tab2.layout = QtWidgets.QGridLayout()

        self.ampCalibrationUI = self.addUIObject(CalibrationUI(), self.tab2, 0, 0, 1, 3)
        self.ampCalibrationUI.initAmplitudeUI()

        self.scopeConfigUI = self.addUIObject(ScopeConfigUI(), self.tab2, 1, 2, 1, 1)

        self.tab2.setLayout(self.tab2.layout)


    def initTab3(self):
        """Lay out the first tab"""

        self.tab3 = QtWidgets.QWidget()
        self.tabs.addTab(self.tab3, "Frequency calibration")

        self.tab3.layout = QtWidgets.QGridLayout()

        self.freqCalibrationUI = self.addUIObject(CalibrationUI(), self.tab3, 0, 0, 1, 3)
        self.freqCalibrationUI.initFrequencyUI()

        self.tab3.setLayout(self.tab3.layout)


    def addUIObject(self, UIObject, tab, y, x, dy=1, dx=1):
        """Place an abstract GUI widget on a grid layout"""

        obj = UIObject
        tab.layout.addWidget(obj, y, x, dy, dx)
        return obj


    def displayErrorMessage(self, string):
        """Change log box color to red and display an error message"""

        self.networkServerUI.logBox.setStyleSheet("background-color: rgb(255, 0, 0);")
        self.networkServerUI.displayMessage(string)


class MicrowavePulseUI(QtWidgets.QWidget):
    """An interface to set the ionisation microwave pulse parameters"""

    def __init__(self):
        super(MicrowavePulseUI, self).__init__()

        self.mw_duration = 0.05
        self.mw_delay = 0.25

        self.init_ui()

    def init_ui(self):

        self.layout = QtWidgets.QGridLayout(self)

        self.enable_box = QtWidgets.QCheckBox()
        self.enable_box.setChecked(True)

        self.layout.addWidget(Label("Microwave Rydberg destroyer", 18), 0, 0, 1, 4)
        self.layout.addWidget(Label("Enable pulse", 14), 1, 0)
        self.layout.addWidget(self.enable_box, 1, 1)
        self.layout.addWidget(Label("Memory segment", 14), 2, 0)
        self.add_segment_selector(num_segments=1)
        self.layout.addWidget(self.segment_selector, 2, 1)

        self.create_boxes()
        self.format_boxes(font_size=16)
        self.add_boxes(offset_y=1, offset_x=2)
        self.connect_boxes()

    def add_segment_selector(self, num_segments):
        """
        A drop-down menu to choose which memory segment hosts a microwave pulse

        Parameters :
        ------------
        num_segments : integer
            How many possible number of segments
        """
        self.segment_selector = QtWidgets.QComboBox()
        self.segment_selector.addItems([str(i+1) for i in range(num_segments)])
        self.segment_selector.setCurrentIndex(0)


    def update_segment_selector(self, new_number):
        """
        Change the menu entries of the waveform number selector

        Parameters:
        -----------
        new_number : integer
            New number of entries
        """
        length = self.segment_selector.count()

        if new_number == length:
            pass
        elif new_number < length:
            for i in range(length-1, new_number-1, -1):
                self.segment_selector.removeItem(i)
        else:
            for i in range(length, new_number, 1):
                self.segment_selector.addItem(str(i+1))

    def monitor(self, profileDisplay):
        profileDisplay.waveFormNumberUpdated.connect(self.update_segment_selector)

    def create_boxes(self):

        self.duration_box = QtWidgets.QLineEdit()
        self.delay_box = QtWidgets.QLineEdit()

        self.duration_box.setText(str(self.mw_duration))
        self.delay_box.setText(str(self.mw_delay))

    def format_boxes(self, font_size):
        for box in [self.duration_box, self.delay_box]:
            box.setValidator(QtGui.QDoubleValidator())
            box.setMaxLength(6)
            font = box.font()
            font.setPointSize(font_size)
            box.setFont(font)

    def add_boxes(self, offset_y, offset_x):
        self.layout.addWidget(Label("Pulse duration", 14), offset_y, offset_x)
        self.layout.addWidget(self.duration_box, offset_y, offset_x+1, 1, 1)
        self.layout.addWidget(Label("Pulse delay", 14), offset_y+1, offset_x)
        self.layout.addWidget(self.delay_box, offset_y+1, offset_x+1, 1, 1)

    def connect_boxes(self):
        self.duration_box.textChanged[str].connect(self.set_mw_duration)
        self.delay_box.textChanged[str].connect(self.set_mw_delay)

        self.enable_box.stateChanged.connect(self.set_interface)

    def set_mw_delay(self, text):
        try:
            self.mw_delay = float(text)
        except Exception as e:
            print(e)
            self.mw_delay = 0.

    def set_mw_duration(self, text):
        try:
            self.mw_duration = float(text)
        except Exception as e:
            print(e)
            self.mw_duration = 0.


    def set_interface(self):
        is_disabled = not self.enable_box.isChecked()
        self.duration_box.setDisabled(is_disabled)
        self.delay_box.setDisabled(is_disabled)
        self.segment_selector.setDisabled(is_disabled)

    def get_segment_number(self):
        return int(self.segment_selector.currentText())



def main():

    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QtWidgets.QApplication(sys.argv)

    guiRb87 = MainUI('Rb87')
    guiRb85 = MainUI('Rb85')
    app.exec_()

    # ui = MicrowavePulseUI()
    # ui.show()
    # sys.exit(app.exec_())

if __name__ == '__main__':
    main()
