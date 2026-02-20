"""This module provides a framework for calibrating the nonlinear AOM response.
Custom waveforms are uploaded to the AWG in order to calibrate the amplitude and
frequency response."""

import os
import numpy as np

from pyqtgraph.Qt import QtCore
from scipy.optimize import curve_fit
import matplotlib.pyplot as plt
from ScopeComm import RigolScope
from AWGNetworkServer import AlignmentControlClient
from AWGWaveForms import WaveForm, WaveFormHandler
from AWGWaveForms import CORRECTION_FILE_AMP, CORRECTION_FILE_FREQ, AMPLITUDE_SCALING

SQUARE_PULSE_PARAMETERS = {'amplitudeFunction':'RabiPulse', 'time':3.7, 'delay':0, 'A':1.}
SWEEP_PARAMETERS = {'frequencyFunction':'linearSweep', 'time':3.5, 'delay':0.1,
                    'fMin':-20, 'fMax':20}
RAMP_PARAMETERS = {'amplitudeFunction':'twinky', 'time':3.7, 'width':3.7, 'width2':0}

SCOPECHANNEL = 1


def tanh_box(t, x_0, width, sigma, A=1, offset=0):
    """Fitting function for square pulses with tanh slopes"""
    return 0.5*A*(np.tanh((t-x_0)/float(sigma)) - np.tanh((t-x_0-width)/float(sigma))) + offset


def nearest_index(array, val):
    """Find the index of an array element which is closest to a given value

    Parameters:
    -----------
    array : array-like
        Input array
    val : float
        Value to be found

    Returns:
    --------
    integer
        Index of nearest value
    """
    if val is not None:
        index = (np.abs(array-val)).argmin()
    else:
        index = 0
    return index

def running_mean(x, N):
    """Create a running average of an array

    Parameters :
    ------------
    x : array-like
        Input array
    N : integer
        Size of averaging window
    """

    csum = np.cumsum(np.insert(x, 0, 0))
    return (csum[N:] - csum[:-N]) / float(N)



class PulseCalibration(QtCore.QThread):
    """TODO: PORT REMAINING CALIBRATION FUNCTIONS FROM AWG_CONTROLLER HERE"""

    signalAcquired = QtCore.Signal(int)

    def __init__(self, hardware, scope_channel = SCOPECHANNEL):
        super(PulseCalibration, self).__init__()
        #self.scope = RigolScope("10.135.71.249")
        self.scope = RigolScope("128.146.34.35")
        self.hardware = hardware
        self.waveform_handler = WaveFormHandler()
        self.scope_channel = scope_channel

    def setup_scope(self):
        """Set the oscilloscope parameters used to nicely view the calibration pulses"""
        self.scope.set_channel_scale(self.scope_channel, 0.05)
        self.scope.set_channel_offset(self.scope_channel, -0.07)
        self.scope.set_time_scale(0.5e-6)
        self.scope.set_time_offset(6.4e-6) #6.4e-6

        self.scope_timebase = self.scope.get_channel_data(channel=self.scope_channel,
                                                          force_channel_setting=True)[0]

    def get_pulse(self, channel=SCOPECHANNEL):
        """Trigger the AWG to output the last stored pulse and read in the scope trace"""
        self.hardware.force_trigger()
        data = self.scope.get_channel_data(self.scope_channel, force_channel_setting=False)[1]
        return data

    def get_average_pulse(self, N, channel=SCOPECHANNEL):
        """For some reason the first trace is filled with zeros, so drop it"""
        ### Stop the alignment interface from moving the beams during calibration
        #alignment_client = AlignmentControlClient() ##KEVIN PUT BACK IN LATER?
        #alignment_client.send_stop()
        try:
            data = np.zeros((N+1, len(self.scope_timebase)))
        except:
            self.scope_timebase = self.scope.get_channel_data(self.scope_channel,
                                                              force_channel_setting=False)[0]
            data = np.zeros((N+1, len(self.scope_timebase)))
        for i in range(N+1):
            self.signalAcquired.emit(i)
            data[i] = self.get_pulse(self.scope_channel)
            print("Data values are:")
            print(data[i])
        return self.scope_timebase, np.mean(data[1:], axis=0)

    def set_square_pulse(self,CARRIERFREQUENCY):
        """Define a square pulse to upload to the AWG"""
        waveform = WaveForm(amplitudeScaling=1.,carrier_frequency=CARRIERFREQUENCY)
        self.waveform_handler.processAmplitudeParams(waveform, SQUARE_PULSE_PARAMETERS)
        waveform.generateWaveForm(correct_amplitude=False, addResonantDetuning=False)
        return waveform


    def fit_square_pulse(self, pulse_data):
        """Fit a tanh-box function to the measured light pulse"""
        self.scope_timebase = self.scope.get_channel_data(channel=self.scope_channel,
                                                          force_channel_setting=False)[0]
        p_0 = [0.5e-6, 4.7e-6, 10e-9, 0.3, -0.007]
        popt, _ = curve_fit(tanh_box, self.scope_timebase, pulse_data, p0=p_0)

        independently_calculated_offset_num_pts = 100
        independently_calculated_offset = np.mean(pulse_data[:independently_calculated_offset_num_pts])

        # Use an independent method for manually setting the offset in the fit.
        popt[3] += (popt[4] - independently_calculated_offset)
        popt[4] = independently_calculated_offset


        square_pulse_fit_params = {'T0':popt[0],
                                   'Width':popt[1],
                                   'RiseTime':popt[2],
                                   'Height':popt[3],
                                   'Offset':popt[4]}
        return popt, square_pulse_fit_params


    def set_ramp(self,CARRIERFREQUENCY, correct_amplitude=False):
        """Define a linear amplitude ramp to upload to the AWG"""
        wave_form = WaveForm(amplitudeScaling=1.,carrier_frequency=CARRIERFREQUENCY)
        self.waveform_handler.processAmplitudeParams(wave_form, RAMP_PARAMETERS)
        wave_form.generateWaveForm(correct_amplitude=correct_amplitude,
                                   addResonantDetuning=False)
        return wave_form


    def correct_ramp(self, ramp, height, offset):
        """Calculate an additive correction factor for each amplitude value, to
        be applied to any waveform later in order to make the AOM intensity
        proportional to the desired amplitude"""
        window_size = 10
        ramp_dat = running_mean(ramp, window_size)
        x = np.linspace(0.001, 1, len(ramp_dat))
        # x_dat = x[::len(ramp_dat)//300]
        # ramp_dat = ramp_dat[::len(ramp_dat)//300]
        x_dat = x[::3]
        ramp_dat = ramp_dat[::3]

        ideal_ramp = height*np.linspace(0.0, 1, len(ramp_dat)) + offset
        indices_ideal = np.arange(len(ideal_ramp)) # Indices of ideal ramp

        # At this point: we have a measured curve of deflection efficiency vs. RF amplitude (ramp_dat vs. x_dat)
        # We now construct the ideal version of this curve with perfect linear response (ideal_ramp vs. indices_ideal)
        #
        # Now: for the i-th x-coordinate in the measured ramp, we know how much power is coming out (ramp_dat[i], with x=x_dat[i])
        # and we also know how much power should be coming out (ideal_ramp[i]).
        #
        # Let's find the index j such that ramp_dat[j] = ideal_ramp[i].
        # Then, whenever the user requests amplitude x_dat[i], we will actually supplement it to x_dat[j].

        dense_x_dat = np.linspace(x_dat[0], x_dat[-1], 10000)
        dense_ramp_dat = np.interp(dense_x_dat, x_dat, ramp_dat)

        corrected_j_index = [nearest_index(dense_ramp_dat, ideal_ramp[i]) for i in range(len(ramp_dat))]
        correction_offsets = dense_x_dat[corrected_j_index] - x_dat


        #indices_ramp = [nearest_index(ramp_dat, x) for x in ideal_ramp]
        #correction = x_dat[indices_ramp] - x_dat[indices_ideal]

        np.savez(CORRECTION_FILE_AMP, A=x_dat, CORR=correction_offsets)

    def set_sweep(self, CARRIERFREQUENCY, correct_amplitude=True, correct_for_detuning=False):
        """Define a ramp to upload to the AWG"""

        waveform = WaveForm(amplitudeScaling=AMPLITUDE_SCALING, carrier_frequency=CARRIERFREQUENCY)
        self.waveform_handler.processAmplitudeParams(waveform, SQUARE_PULSE_PARAMETERS)
        self.waveform_handler.processFrequencyParams(waveform, SWEEP_PARAMETERS)
        waveform.generateWaveForm(correct_amplitude=correct_amplitude,
                                  correct_for_detuning=correct_for_detuning,
                                  addResonantDetuning=False)
        return waveform

    def correct_sweep(self, sweep_dat, height, offset, start_freq, end_freq):
        """Calculate a multiplicative correction factor for each _frequency_
        value, to be applied to a waveform's _amplitude_ later in order to make
        the AOM intensity independent of frequency.

        For this to work, a target amplitude smaller than 1 is necessary.
        However, the user does not need to think about this smaller target
        amplitude. Any waveform you define between 0 and 1 amplitude will at
        the end be reduced in amplitude in the background."""
        target = AMPLITUDE_SCALING
        ### MINUS SIGN BECAUSE AOM IS ON NEGATIVE ORDER ###
        freq_dat = np.linspace(-start_freq, -end_freq, len(sweep_dat))
        correction = target*height/(sweep_dat-offset)
        if os.path.isfile(CORRECTION_FILE_FREQ):
            old_correction = np.load(CORRECTION_FILE_FREQ)['CORR']
            if len(correction) == len(old_correction):
                correction *= old_correction
        np.savez(CORRECTION_FILE_FREQ, det=freq_dat, CORR=correction,
                 dat=sweep_dat, datOff=sweep_dat-offset, height=height)

    def reset_calibration(self, filename):
        """Remove the calibration file if it exists"""
        if os.path.isfile(filename):
            os.remove(filename)
        else:
            pass
