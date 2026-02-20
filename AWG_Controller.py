import csv
import sys
import socket
import signal
import numpy as np

from pyqtgraph.Qt import QtGui, QtCore
from PyQt5 import QtWidgets 
from PyQt5.QtWidgets import QLabel 

from AWGHardware import AWGHardware
from AWGNetworkServer import NetworkServer
from UI import MainUI, fitLinePen, greenLinePen, greenDashLinePen
from PulseCalibration import PulseCalibration, tanh_box
from PulseCalibration import SQUARE_PULSE_PARAMETERS, SWEEP_PARAMETERS, SCOPECHANNEL
from AWGWaveForms import blueAOM_Rb87, blueAOMWaveForm_Rb87, blueAOMWaveForm_Rb87_fullAmp, blueAOM_Rb85, blueAOMWaveForm_Rb85, blueAOMWaveForm_Rb85_fullAmp
from AWGWaveForms import WaveForm, WaveFormProfile, WaveFormHandler
from AWGWaveForms import AMPLITUDE_SCALING, SAMPLESTEP
from AWGWaveForms import CORRECTION_FILE_AMP, CORRECTION_FILE_FREQ

CARRIERFREQUENCY_RB85 = 250            #CHANGE THESE VALUES (Use this for 240MHz AOMs at 1GSa/s)
CARRIERFREQUENCY_RB87 = 187.5            #UPDATE THESE VALUES (Use this for 180MHz AOMs at 1 GSa/s)

def nearest_index(array, val):
    """Get the index of the closest value to 'val' in an array"""
    if val != None:
        return (np.abs(array-val)).argmin()
    else:
        return 0
    
flags = {
    'constructor1_received': False,
    'constructor2_received': False,
    'both_received': False,
}



class AWG_Controller():

    sync = False
    
    def __init__(self, guiRb, hardware, atom_type, CARRIERFREQUENCY, blueAOM, blueAOMWaveForm, blueAOMWaveForm_fullAmp):

        self.hardware = hardware
        self.gui = guiRb
        self.atom_type = atom_type
        if self.atom_type == 'Rb87':
            self.atom = 0
        else:
            self.atom = 1

        self.waveform_handler = WaveFormHandler()
        self.pCal = PulseCalibration(self.hardware, scope_channel=1 if atom_type == 'Rb87' else 2)
        self.previous_command = 'STUB'
        self.CARRIERFREQUENCY = CARRIERFREQUENCY
        self.blueAOM = blueAOM
        self.blueAOMWaveForm = blueAOMWaveForm
        self.blueAOMWaveForm_fullAmp = blueAOMWaveForm_fullAmp
        self.refreshSequence()

        self.startServer()
        self.connectButtons()
        self.connectProgressBars()


    def startServer(self):
        """
        Set the IP address and ports for network communication.

        Connect signals coming from network threads to actions of AWG controller, i.e.
        1) Detection of network server status
        2) Processing command strings from experimental control
        3) Receiving wave form files
        4) Receiving commands to calibrate pulses
        5) Receiving commands to set the pulse parameters
        """
        if self.atom_type == 'Rb87':
            self.PORT = 2345    # For transmitting commands
            self.PORT2 = 2346   # For uploading pulse files remotely
            self.PORT3 = 2347       # For triggering calibration
            self.PORT4 = 2348       # For setting pulse parameters
        else:
            self.PORT = 2445    # For transmitting commands
            self.PORT2 = 2446   # For uploading pulse files remotely
            self.PORT3 = 2447       # For triggering calibration
            self.PORT4 = 2448       # For setting pulse parameters
        #self.local_ip = "192.168.10.10"
        #self.local_ip = "10.135.71.107"
        self.local_ip = "128.146.34.178"
        #self.local_ip = "127.0.0.1"
        ### Main thread for processing commands from experimental control ###
        self.networkThread = NetworkServer(self.local_ip, self.PORT)
        self.listeningNetworkThread = NetworkServer(self.local_ip, self.LPORT)
        ### Second thread for receiving filenames of new pulses ###
        self.fileThread = NetworkServer(self.local_ip, self.PORT2)
        ### Third thread for triggering calibration ###
        self.calibrationThread = NetworkServer(self.local_ip, self.PORT3)
        ### Fourth thread for setting fields for pulse parameters
        self.pulseParameterThread = NetworkServer(self.local_ip, self.PORT4)

        self.networkThread.serverStartedSignal.connect(self.gui.networkServerUI.updateServerStatus)
        self.networkThread.serverIPSignal.connect(self.gui.networkServerUI.setNetworkAddress)
        self.networkThread.serverPortSignal.connect(self.gui.networkServerUI.setNetworkPort)
        self.networkThread.signalDataReceived.connect(self.mainThreadProcessNetworkData)
        self.fileThread.signalDataReceived.connect(self.uploadWaveFormFromFile)
        self.calibrationThread.signalDataReceived.connect(self.receiveCalibrationCommand)
        self.pulseParameterThread.signalDataReceived.connect(self.updatePulseParameters)

        self.networkThread.start()
        self.fileThread.start()
        self.calibrationThread.start()
        self.pulseParameterThread.start()


    def connectButtons(self):

        self.gui.triggerButton.clicked.connect(self.hardware.force_trigger)
        self.gui.refreshButton.clicked.connect(self.refreshSequence)
        self.gui.profileManager.waveFormUploadButton.clicked.connect(self.generateWaveFormFromGUI)

        self.gui.waveFormReader.uploadButton.clicked.connect(self.uploadWaveFormFromGUI)

        self.gui.ampCalibrationUI.scopeButton.clicked.connect(self.pCal.setup_scope)
        self.gui.ampCalibrationUI.waveButton.clicked.connect(self.refreshSequenceFullAmp)
        self.gui.ampCalibrationUI.squareButton.clicked.connect(self.getAverageSquarePulse)
        self.gui.ampCalibrationUI.rampButton.clicked.connect(lambda: self.getAverageRamp(corrected=False))
        self.gui.ampCalibrationUI.correctedRampButton.clicked.connect(lambda: self.getAverageRamp(corrected=True))
        self.gui.ampCalibrationUI.correctButton.clicked.connect(
                lambda: self.pCal.correct_ramp(ramp=self.rampData, height=self.square_pulse_fit_params['Height'],
                                               offset=self.square_pulse_fit_params['Offset']))

        self.gui.ampCalibrationUI.refreshButton.clicked.connect(self.refreshSequence)
        self.gui.ampCalibrationUI.resetButton.clicked.connect(
                lambda: self.pCal.reset_calibration(CORRECTION_FILE_AMP))
        self.gui.ampCalibrationUI.everythingButton.clicked.connect(self.runFullAmpCalibration)

        self.gui.scopeConfigUI.channelScaleSelector.currentIndexChanged.connect(lambda:
                self.pCal.scope.setChannelScale(SCOPECHANNEL,
                                                self.gui.scopeConfigUI.scaleChange()))

        self.gui.freqCalibrationUI.scopeButton.clicked.connect(self.pCal.setup_scope)
        self.gui.freqCalibrationUI.waveButton.clicked.connect(self.refreshSequenceFullAmp)
        self.gui.freqCalibrationUI.squareButton.clicked.connect(self.getAverageSquarePulse2)
        self.gui.freqCalibrationUI.sweepButton.clicked.connect(lambda: self.getAverageSweep(corrected=False))
        self.gui.freqCalibrationUI.correctedSweepButton.clicked.connect(lambda: self.getAverageSweep(corrected=True))
        self.gui.freqCalibrationUI.correctButton.clicked.connect(
                lambda: self.pCal.correct_sweep(sweep_dat=self.sweep_data,
                                                height=self.square_pulse_fit_params2['Height'],
                                                offset=self.square_pulse_fit_params2['Offset'],
                                                start_freq=SWEEP_PARAMETERS['fMin'],
                                                end_freq=SWEEP_PARAMETERS['fMax']))

        self.gui.freqCalibrationUI.refreshButton.clicked.connect(self.refreshSequence)
        self.gui.freqCalibrationUI.resetButton.clicked.connect(
                lambda: self.pCal.reset_calibration(CORRECTION_FILE_FREQ))
        self.gui.freqCalibrationUI.everythingButton.clicked.connect(self.runFullFreqCalibration)


    def connectProgressBars(self):
        """Set progress bars to display percentage of acquired average pulses
        for AOM calibration"""

        self.pCal.signalAcquired.connect(self.gui.ampCalibrationUI.updateProgressBar)
        self.pCal.signalAcquired.connect(self.gui.freqCalibrationUI.updateProgressBar)


    def writeToAWG(self, waveform, fullSequence=True, padWithSignal=False,
                   reduceAmplitude=False, segment_number=1, atom = 0):
        """
        Upload a wave form or a sequence of wave forms to the AWG.

        Parameters:
        -----------
        waveform : array-like
            Wave form that gets written into first memory segment
        fullSequence : bool
            Whether to overwrite all segments of memory
        padWithSignal : bool
            Whether to have a constant signal on before the wave form segment.
            Used for pulse calibration
        reduceAmplitude : bool
            Whether to suppress the amplitude of the AOM by AMPLITUDE_SCALING factor
        segment_number : integer
            if fullSequence is False, determine which segment to write a single wave form into
        """

        numSegs = 1920
        zeroArray = np.zeros(numSegs, dtype=np.int16)
        zeroArrayShort = np.zeros(192, dtype=np.int16)
        if padWithSignal:
            padWaveForm = WaveForm(duration=numSegs*SAMPLESTEP,
                                   carrier_frequency=self.CARRIERFREQUENCY,
                                   amplitudeScaling=1.)
            padWaveForm.generateWaveForm(correct_amplitude=False)
            padArray = padWaveForm.waveForm[:numSegs]
            padArray0 = padWaveForm.waveForm[:192]
        else:
            padArray0 = np.zeros(192, dtype=np.int16)
            padArray = zeroArray

        segment1 = padArray0
        segment2 = padArray0
        segment3 = padArray0

        if self.gui.microwave_pulse_ui.enable_box.isChecked():
            mw_segment = self.gui.microwave_pulse_ui.get_segment_number()
        else:
            mw_segment = None
        apply_mw_pulse = (segment_number == mw_segment)
        mw_delay_samples =\
                int(self.gui.microwave_pulse_ui.mw_delay / SAMPLESTEP) if apply_mw_pulse else 0
        mw_duration_samples =\
                int(self.gui.microwave_pulse_ui.mw_duration / SAMPLESTEP) if apply_mw_pulse else 0

        if segment_number == 1:
            segment1 = waveform
        elif segment_number == 2:
            segment2 = waveform
        elif segment_number == 3:
            segment3 = waveform
        
        if reduceAmplitude:
            data_segments = [padArray0,
                            padArray,
                            zeroArray,
                            segment1,
                            zeroArrayShort,
                            segment2,
                            zeroArrayShort,
                            segment3,
                            zeroArray,
                            zeroArray,
                            self.blueAOMWaveForm]
        else:
            data_segments = [padArray0,
                            padArray,
                            zeroArray,
                            segment1,
                            zeroArrayShort,
                            segment2,
                            zeroArrayShort,
                            segment3,
                            zeroArray,
                            zeroArray,
                            self.blueAOMWaveForm_fullAmp]

        #print('num idle loops =' + str(self.gui.waveFormReader.num_idle_loops))
        #print('num idle loops 2 =' + str(self.gui.waveFormReader.num_idle_loops_2))
        loops = [1, 1, 1, 1, int(self.gui.waveFormReader.num_idle_loops), 1, int(self.gui.waveFormReader.num_idle_loops_2), 1, 1, 20, 1]

        if fullSequence:
            import csv
            output_file = f'data{self.atom}.csv'

            with open(output_file, 'w', newline='') as csvfile:
                csv_writer = csv.writer(csvfile)
                csv_writer.writerows(data_segments)
            self.hardware.write_waveform_sequence(data_segments, loops,
                                                  trig_segment=1, restart_card=True, atom = self.atom)
            print('full sequence is being run')
        else:
            offset = 3
            segment_array_index = [3, 5, 7]
            if segment_number == 1:
                AWG_segment_index = 3
            if segment_number == 2:
                AWG_segment_index = 5
            if segment_number == 3:
                AWG_segment_index = 7

            #index = segment_number + offset - 1   # Minus one because we're counting from 1 up
            err = self.hardware.write_memory_segment(AWG_segment_index, waveform,
                                                     trig=False, mw_pulse=apply_mw_pulse,
                                                     mw_delay_samples=mw_delay_samples,
                                                     mw_duration_samples=mw_duration_samples, atom = self.atom)
            err = self.hardware.setup_sequence(data_segments, loops)
            #print('full sequence is not being run')

    def process_waveform_segment(self, segment, waveForm, segNumber):

        error_thrown = False

        if segment.frequencyDict:       # Check if dict is not empty
            try:
                self.waveform_handler.processFrequencyParams(waveForm,
                                                             segment.frequencyDict)
            except Exception as e:
                error_thrown = True
                error_message = "Error in frequency profile %i:\n"%(segNumber + 1)
                self.gui.displayErrorMessage(error_message + str(e))
        if segment.amplitudeDict:       # Check if dict is not empty
            try:
                self.waveform_handler.processAmplitudeParams(waveForm,
                                                            segment.amplitudeDict)
            except Exception as e:
                error_thrown = True
                error_message = "Error in amplitude profile %i:\n"%(segNumber + 1)
                self.gui.displayErrorMessage(error_message + str(e))
        if segment.phaseDict:       # Check if dict is not empty
            try:
                self.waveform_handler.processPhaseParams(waveForm,
                                                         segment.phaseDict)
            except Exception as e:
                error_thrown = True
                error_message = "Error in phase profile %i:\n"%(segNumber + 1)
                self.gui.displayErrorMessage(error_message + str(e))
        return error_thrown


    def processAWGCommand(self, command):
        """
        Process remote command from experimental control to generate a wave form
        and upload it to the AWG

        Parameters :
        ------------
        command : string
            Remote command from experimental control software
        """
        global flags
        while flags['both_received'] == False:
            if command.contains('SYNC'):
                continue
            else:
                break
            
        if command.startswith('SOFTRESET'):
            # print('SOFT RESET')
            self.hardware.stop_card()
            self.hardware.start_card(force_trigger = False)
            if command.split("\n")[1:] == self.previous_command.split("\n")[1:]: #if this is the same command as last (modulo the softreset), move on
                return

        if command.startswith('RESETANDTRIG'):
            print('RESETANDTRIG')
            self.hardware.stop_card()
            self.hardware.start_card(force_trigger = True)
            return

        self.previous_command = command

        segments, mw_delay, mw_duration = self.waveform_handler.parseAWGCommandString(command)
        self.update_microwave_parameters(mw_delay, mw_duration)
        segment = segments[0]
        #for i, segment in enumerate(segments):
        for i in range(1):
            if segment.ignore:
                continue
            waveForm = WaveForm(amplitudeScaling=AMPLITUDE_SCALING,
                                light_shift=self.gui.waveFormReader.light_shift,
                                resonant_detuning=self.gui.waveFormReader.detuning,carrier_frequency=self.CARRIERFREQUENCY)
            if segment.isEmpty():
                waveForm.amplitudeScaling = 0 #Turn off waveform
                waveForm.generateWaveForm()
                error_thrown = False
            else:
                error_thrown = self.process_waveform_segment(segment=segment,
                                                             waveForm=waveForm,
                                                             segNumber=i)
            if not error_thrown:
                waveForm.generateWaveForm(correct_amplitude=True,
                                          correct_for_detuning=True,
                                          correctLightShift=True,
                                          addResonantDetuning=True)
                ### Trim waveform to remove all trailing zeros ###
                self.waveform_handler.trimWaveForm(waveForm)
                #np.savetxt('posttrim.csv',waveForm.waveForm,delimiter = ',')
                ### Upload wave form ###
                self.writeToAWG(waveForm.waveForm, fullSequence=False,
                                reduceAmplitude=True, segment_number=(i+1), atom = self.atom)
                #print("How many times did it do this?")
                # try:
                #     self.gui.profileDisplay.plotWaveForm(waveForm, column=i)
                # except:
                #     pass

        ### TODO: If the command demands more segments than displayed, update the display


    def receiveCalibrationCommand(self, string):
        """Process remote calibration command"""
        netString = [str(i) for i in string.split('\n')]
        command = netString[0]

        if command == 'CALIBRATE AMP':
            self.runFullAmpCalibration()
        elif command == 'CALIBRATE FREQ':
            self.runFullFreqCalibration()


    def updatePulseParameters(self, string):

        netString = [str(i) for i in string.split('\n')]
        command = netString[0]

        try:
            keyword,value = [i.strip() for i in command.split('=')]
            if keyword == "RABIFREQUENCY":
                self.gui.waveFormReader.resonant_rabi_frequency_box.textChanged[str].disconnect()
                self.gui.waveFormReader.set_rabi_frequency(value)
                self.gui.waveFormReader.resonant_rabi_frequency_box.setText(str(value))
                self.gui.waveFormReader.resonant_rabi_frequency_box.textChanged[str].connect(self.gui.waveFormReader.set_rabi_frequency)
            elif keyword == "LIGHTSHIFT":
                self.gui.waveFormReader.light_shift_box.textChanged[str].disconnect()
                self.gui.waveFormReader.set_light_shift(value)
                self.gui.waveFormReader.light_shift_box.setText(str(value))
                self.gui.waveFormReader.light_shift_box.textChanged[str].connect(self.gui.waveFormReader.set_light_shift)
            elif keyword == "DETUNING":
                self.gui.waveFormReader.resonant_detuning_box.textChanged[str].disconnect()
                self.gui.waveFormReader.set_detuning(value)
                self.gui.waveFormReader.resonant_detuning_box.setText(str(value))
                self.gui.waveFormReader.resonant_detuning_box.textChanged[str].connect(self.gui.waveFormReader.set_detuning)
            else:
                pass
        except Exception as e:
            self.gui.displayErrorMessage("Error in setting pulse parameters:\n"+ str(e))


    def mainThreadProcessNetworkData(self, string):
        """Receive command string from experimental control and process it"""
        #self.gui.networkServerUI.displayReceivedCommand(command=string)
        global flags
        if self.atom_type == 'Rb87':
            flags['constructor1_received'] = True
        else:
            flags['constructor2_received'] = True
        
        if flags['constructor1_received'] and flags['constructor2_received']:
            flags['both_received'] = True

        self.processAWGCommand(string)


    def update_microwave_parameters(self, mw_delay, mw_duration):
        if mw_delay is not None:
            self.gui.microwave_pulse_ui.delay_box.textChanged[str].disconnect()
            self.gui.microwave_pulse_ui.set_mw_delay(mw_delay)
            self.gui.microwave_pulse_ui.delay_box.setText(str(mw_delay))
            self.gui.microwave_pulse_ui.delay_box.textChanged[str].connect(self.gui.microwave_pulse_ui.set_mw_delay)

        if mw_duration is not None:
            self.gui.microwave_pulse_ui.duration_box.textChanged[str].disconnect()
            self.gui.microwave_pulse_ui.set_mw_duration(mw_duration)
            self.gui.microwave_pulse_ui.duration_box.setText(str(mw_duration))
            self.gui.microwave_pulse_ui.duration_box.textChanged[str].connect(self.gui.microwave_pulse_ui.set_mw_duration)


    def generateWaveFormFromGUI(self):
        """Generates wave forms from the parameter tables"""

        waveForm = WaveForm(amplitudeScaling=AMPLITUDE_SCALING,
                            light_shift=self.gui.waveFormReader.light_shift,
                            resonant_detuning=self.gui.waveFormReader.detuning,carrier_frequency=self.CARRIERFREQUENCY)
        waveFormProfile = WaveFormProfile()
        waveFormNumber = self.gui.profileManager.getWaveFormNumber()

        freqArgs = self.gui.profileManager.frequencyProfileSelector.getArguments()
        ampArgs = self.gui.profileManager.amplitudeProfileSelector.getArguments()
        phaseArgs = self.gui.profileManager.phaseProfileSelector.getArguments()

        freqFuncName = self.gui.profileManager.frequencyProfileSelector.menu.currentText()
        ampFuncName = self.gui.profileManager.amplitudeProfileSelector.menu.currentText()
        phaseFuncName = self.gui.profileManager.phaseProfileSelector.menu.currentText()


        try:
            self.gui.networkServerUI.logBox.setStyleSheet("background-color: rgb(255, 255, 255);")
            self.gui.networkServerUI.displayMessage("Uploaded from GUI")
            error_syndrome = "frequency"

            if freqFuncName != 'None':
                freqFunc = getattr(waveFormProfile, freqFuncName)
                waveForm.setFrequencyProfile(freqFunc, **freqArgs)

            error_syndrome = "amplitude"
            if ampFuncName != 'None':
                ampFunc = getattr(waveFormProfile, ampFuncName)
                waveForm.setAmplitudeProfile(ampFunc, **ampArgs)

            error_syndrome = "phase"
            if phaseFuncName != 'None':
                phaseFunc = getattr(waveFormProfile, phaseFuncName)
                waveForm.setPhaseProfile(phaseFunc, **phaseArgs)

            error_syndrome = "uploading"

            try:
                waveForm.generateWaveForm(correct_amplitude=True,
                                          correct_for_detuning=True,
                                          correctLightShift=True,
                                          addResonantDetuning=True)
            except Exception as e:
                self.gui.displayErrorMessage("Error in generating waveform:\n"+str(e))

            ### Trim waveform to remove all trailing zeros ###
            self.waveform_handler.trimWaveForm(waveForm)

            self.writeToAWG(waveForm.waveForm, fullSequence=False,
                            reduceAmplitude=True, segment_number=waveFormNumber)

            self.gui.profileDisplay.plotWaveForm(waveForm, column=waveFormNumber-1)

        except Exception as e:
            self.gui.displayErrorMessage("Error in %s profile:\n"%(error_syndrome) + str(e))


    def refreshSequence(self):

        self.writeToAWG(self.blueAOMWaveForm, fullSequence=True, reduceAmplitude=True)
        #print("ATOM FLAG: ", self.atom)
        #self.hardware.write_waveform_sequence(2*[self.blueAOMWaveForm], [1, 1], self.atom)
        #self.gui.profileDisplay.plotWaveForm(self.blueAOM, column=0)
        #self.gui.profileDisplay.plotWaveForm(blueAOM, column=1)
        #self.gui.profileDisplay.plotWaveForm(blueAOM, column=2)


    def refreshSequenceFullAmp(self):

        self.writeToAWG(self.blueAOMWaveForm_fullAmp, fullSequence=True,
                        reduceAmplitude=False, atom = self.atom)
        try:
            self.gui.profileDisplay.plotWaveForm(self.blueAOM, column=0)
        except Exception as e:
            self.gui.displayErrorMessage("Error:\n%s"%(str(e)))


    def uploadWaveFormFromFile(self, filename):

        waveFormNumber = self.gui.profileManager.getWaveFormNumber()

        omega0 = self.gui.waveFormReader.RabiFrequency
        delta0 = self.gui.waveFormReader.detuning
        light_shift = self.gui.waveFormReader.light_shift
        wf = self.waveform_handler.getWaveFormFromFile(filename, omega0=omega0,
                                                       delta0=delta0,
                                                       light_shift=light_shift)
        self.writeToAWG(wf.waveForm, fullSequence=False, reduceAmplitude=True,
                        segment_number=waveFormNumber, atom = self.atom)
        self.gui.profileDisplay.plotWaveForm(wf, column=waveFormNumber-1)


    def uploadWaveFormFromGUI(self):

        try:
            filename = self.gui.waveFormReader.filename
            self.uploadWaveFormFromFile(filename)
            self.gui.networkServerUI.logBox.setStyleSheet("background-color: rgb(255, 255, 255);")
            self.gui.networkServerUI.displayMessage("Uploaded waveform %s"%(filename))
        except Exception as e:
            self.gui.displayErrorMessage(str(e))


    def getAverageSquarePulse(self):
        """Update the plot trace showing averaged scope data of square pulse"""
        wf = self.pCal.set_square_pulse(self.CARRIERFREQUENCY)
        self.writeToAWG(wf.waveForm, fullSequence=True, padWithSignal=True,
                        reduceAmplitude=False,atom = self.atom)
        self.gui.profileDisplay.plotWaveForm(wf)
        _,dat = self.pCal.get_average_pulse(self.gui.ampCalibrationUI.Average)
        print(dat)
        self.gui.ampCalibrationUI.squarePulsePlotData.clear()
        self.gui.ampCalibrationUI.squarePulsePlotData.setData(1e6*self.pCal.scope_timebase, 1000*dat) # Plot mV over us

        popt, self.square_pulse_fit_params = self.pCal.fit_square_pulse(dat)
        self.gui.ampCalibrationUI.square_pulse_fit_data.setData(1e6*self.pCal.scope_timebase, 1000*tanh_box(self.pCal.scope_timebase, *popt), pen=fitLinePen)


    def getAverageRamp(self, corrected=False):
        """Update the plot trace showing averaged scope data of intensity ramp"""

        wf = self.pCal.set_ramp(self.CARRIERFREQUENCY,correct_amplitude=corrected)
        self.writeToAWG(wf.waveForm, fullSequence=True, padWithSignal=True,
                        reduceAmplitude=False,atom = self.atom)
        self.gui.profileDisplay.plotWaveForm(wf)

        _, dat = self.pCal.get_average_pulse(self.gui.ampCalibrationUI.Average)

        rampBeginning = self.square_pulse_fit_params['T0']
        rampEnd = rampBeginning + self.square_pulse_fit_params['Width']# - self.square_pulse_fit_params['RiseTime']
        i0 = nearest_index(self.pCal.scope_timebase, rampBeginning)
        i1 = nearest_index(self.pCal.scope_timebase, rampEnd) - 1  # Minus 1 because the ramp sometimes drops off already

        self.rampTime = self.pCal.scope_timebase[i0:i1]
        self.rampData = dat[i0:i1]

        self.gui.ampCalibrationUI.rampPlotData.setData(1e6*self.pCal.scope_timebase,
                                                       1000*dat) # Plot mV over us
        self.gui.ampCalibrationUI.rampFitData.setData(1e6*self.rampTime,
                                                      1000*self.rampData,
                                                      pen=fitLinePen)


    def getAverageSquarePulse2(self):
        """Update the plot trace showing averaged scope data of square pulse"""

        wf = self.pCal.set_square_pulse(self.CARRIERFREQUENCY)
        self.writeToAWG(wf.waveForm, fullSequence=True, padWithSignal=True,
                        reduceAmplitude=False,atom = self.atom)
        self.gui.profileDisplay.plotWaveForm(wf)

        _, dat = self.pCal.get_average_pulse(self.gui.freqCalibrationUI.Average)

        self.gui.freqCalibrationUI.squarePulsePlotData.setData(1e6*self.pCal.scope_timebase,
                                                               1000*dat) # Plot mV over us

        popt, self.square_pulse_fit_params2 = self.pCal.fit_square_pulse(dat)
        self.gui.freqCalibrationUI.square_pulse_fit_data.setData(1e6*self.pCal.scope_timebase,
                                                              1000*tanh_box(self.pCal.scope_timebase,
                                                              *popt), pen=fitLinePen)


    def getAverageSweep(self, corrected=False):
        """Update the plot trace showing the averaged scope data"""

        wf = self.pCal.set_sweep(self.CARRIERFREQUENCY, correct_amplitude=True,
                                 correct_for_detuning=corrected)
        self.writeToAWG(wf.waveForm, fullSequence=True, padWithSignal=True,
                        reduceAmplitude=False,atom = self.atom)
        self.gui.profileDisplay.plotWaveForm(wf)

        _, dat = self.pCal.get_average_pulse(self.gui.freqCalibrationUI.Average)

        t0 = SQUARE_PULSE_PARAMETERS['time'] # 4
        t0_ = SWEEP_PARAMETERS['time'] # 3.8
        initialDelay = 0.5*(1.-t0_/t0)

        sweepBeginning = self.square_pulse_fit_params2['T0'] + initialDelay*self.square_pulse_fit_params2['Width'] + 0.5*self.square_pulse_fit_params2['RiseTime']
        sweepEnd = sweepBeginning + t0_/t0*self.square_pulse_fit_params2['Width']
        i0 = nearest_index(self.pCal.scope_timebase, sweepBeginning)
        i1 = nearest_index(self.pCal.scope_timebase, sweepEnd)

        self.sweepTime = self.pCal.scope_timebase[i0:i1]
        self.sweep_data = dat[i0:i1]# - self.square_pulse_fit_params2['Offset']

        self.gui.freqCalibrationUI.sweepPlotData.setData(1e6*self.pCal.scope_timebase,
                                                         1000*dat) # Plot mV over us
        self.gui.freqCalibrationUI.sweepFitData.setData(1e6*self.sweepTime, 1000*(self.sweep_data+0*self.square_pulse_fit_params2['Offset']), pen=fitLinePen)
        self.gui.freqCalibrationUI.sweepPlot.addLine(y=1000*(self.square_pulse_fit_params2['Height']+self.square_pulse_fit_params2['Offset']), pen=greenLinePen)
        self.gui.freqCalibrationUI.sweepPlot.addLine(y=(0*self.square_pulse_fit_params2['Height']+1000*self.square_pulse_fit_params2['Offset']), pen=greenLinePen)
        self.gui.freqCalibrationUI.sweepPlot.addLine(y=1000*(AMPLITUDE_SCALING*self.square_pulse_fit_params2['Height']+self.square_pulse_fit_params2['Offset']), pen=greenDashLinePen)
        self.gui.freqCalibrationUI.sweepPlot.addLine(x=1e6*self.square_pulse_fit_params2['T0'], pen=greenDashLinePen)
        self.gui.freqCalibrationUI.sweepPlot.addLine(x=1e6*(self.square_pulse_fit_params2['T0']+self.square_pulse_fit_params2['Width']), pen=greenDashLinePen)


    def runFullAmpCalibration(self):
        self.pCal.setup_scope()
        self.refreshSequenceFullAmp()
        self.getAverageSquarePulse()
        self.getAverageRamp(corrected=False)
        self.pCal.correct_ramp(ramp=self.rampData,
                              height=self.square_pulse_fit_params['Height'],
                              offset=self.square_pulse_fit_params['Offset'])
        self.getAverageRamp(corrected=True)
        self.refreshSequence()


    def runFullFreqCalibration(self):
        self.pCal.setup_scope()
        self.pCal.reset_calibration(CORRECTION_FILE_FREQ)
        self.refreshSequenceFullAmp()
        self.getAverageSquarePulse2()
        self.getAverageSweep(corrected=False)
        self.pCal.correct_sweep(sweep_dat=self.sweep_data,
                                height=self.square_pulse_fit_params2['Height'],
                                offset=self.square_pulse_fit_params2['Offset'],
                                start_freq=SWEEP_PARAMETERS['fMin'],
                                end_freq=SWEEP_PARAMETERS['fMax'])
        self.getAverageSweep(corrected=True)
        self.refreshSequence()


    def shutdownServer(self):
        """Make artificial connection to server to force it to shut down."""
        self.networkThread.stop()
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect((self.local_ip, self.PORT))

        self.networkThread.wait()


    def shutdown(self):
        """Shut down card"""
        self.hardware.shutdown()


class AWGControllerInitWorker(QtCore.QObject):
    initialized = QtCore.pyqtSignal(object, str)

    def __init__(self, gui, hardware, atom_type, frequency, blueAOM, waveform, full_amp):
        super().__init__()
        self.gui = gui
        self.hardware = hardware
        self.atom_type = atom_type
        self.frequency = frequency
        self.blueAOM = blueAOM
        self.waveform = waveform
        self.full_amp = full_amp

    @QtCore.pyqtSlot()
    def run(self):
        controller = AWG_Controller(
            self.gui, self.hardware, self.atom_type,
            self.frequency, self.blueAOM, self.waveform, self.full_amp
        )
        self.initialized.emit(controller, self.atom_type)


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QtWidgets.QApplication(sys.argv)
    guiRb87 = MainUI('Rb87')
    guiRb85 = MainUI('Rb85')
    hardware = AWGHardware()
    
    controllers = {}

    def on_initialized(controller, atom_type):
        controllers[atom_type] = controller
        print(f"AWG Controller for {atom_type} initialized.")

        if 'Rb87' in controllers and 'Rb85' in controllers:
            print("Both controllers ready.")
            # You can add post-setup logic here

    # Thread 1
    thread87 = QtCore.QThread()
    worker87 = AWGControllerInitWorker(guiRb87, hardware, 'Rb87', CARRIERFREQUENCY_RB87,
                                       blueAOM_Rb87, blueAOMWaveForm_Rb87, blueAOMWaveForm_Rb87_fullAmp)
    worker87.moveToThread(thread87)
    thread87.started.connect(worker87.run)
    worker87.initialized.connect(on_initialized)
    thread87.start()

    # Thread 2
    thread85 = QtCore.QThread()
    worker85 = AWGControllerInitWorker(guiRb85, hardware, 'Rb85', CARRIERFREQUENCY_RB85,
                                       blueAOM_Rb85, blueAOMWaveForm_Rb85, blueAOMWaveForm_Rb85_fullAmp)
    worker85.moveToThread(thread85)
    thread85.started.connect(worker85.run)
    worker85.initialized.connect(on_initialized)
    thread85.start()

    app.exec_()

    if 'Rb87' in controllers:
        controllers['Rb87'].shutdown()
        controllers['Rb87'].shutdownServer()
    if 'Rb85' in controllers:
        controllers['Rb85'].shutdown()
        controllers['Rb85'].shutdownServer()


if __name__ == "__main__":
    main()
