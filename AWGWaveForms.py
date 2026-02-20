"""
Module to generate arbitrary waveforms
"""

import os
import sys

import inspect
import numpy as np

from scipy.interpolate import interp1d
from pyspcm import int16

PATH_DIR = os.path.dirname(sys.argv[0])

# SAMPLESTEP = 0.8e-3               # sampling time (IN MICROSECONDS)
SAMPLESTEP = 1e-3
SAMPLINGRATE = int(1./SAMPLESTEP)   # Sampling rate in MHZ
BYTESPERSAMPLE = 2

ARRAYMAXVALUE = 32767               # Maximum value of waveform amplitude (prevents overflow)
FULLWAVEFORMDURATION = 400#20           # Total duration of funky waveforms in us ###Was 500

AMPLITUDE_SCALING = 0.8

AOMFACTOR = -0.5  # Negative order double-pass AOM

FREQUENCY_FUNCTION_KEYWORD = "frequencyFunction"
AMPLITUDE_FUNCTION_KEYWORD = "amplitudeFunction"
PHASE_FUNCTION_KEYWORD = "phaseFunction"
SEGMENT_KEYWORD = "SEGMENT"
IGNORE_KEYWORD = "IGNORE"
MW_DELAY_KEYWORD = "MW_DELAY"
MW_DURATION_KEYWORD = "MW_DURATION"
SPECIAL_FUNCTION_KEYWORDS = ["tQuench", "fQuench", "quenchDuration", "quenchAmplitude",
							 "tQuench2", "fQuench2", "quenchDuration2", "quenchAmplitude2",
							 "cutoffTime", "tReverse", "delay", "logTime"]

### Finding carrier frequencies ###
# You need to find a frequency f such that 192*SAMPLESTEP*f is integer, where f is in MHz
# so that the waveform is commensurate with its memory segment
# You would also like the sampling rate divided by the resulting frequency to be integer
# to avoid amplitude modulation

# CARRIERFREQUENCY = 195.3125000    # Use this for 200MHz AOMs at 1.25GSa/s
# CARRIERFREQUENCY = 312.5          # Use this for 310MHz AOMs at 1.25GSa/s
#CARRIERFREQUENCY = 250              # Use this for 240MHz AOMs at 1GSa/s
CARRIERFREQUENCY = 187.5            #Use this for 180MHz AOMs at 1 GSa/s

CARRIERFREQUENCY_RB85 = 250              # Use this for 240MHz AOMs at 1GSa/s
CARRIERFREQUENCY_RB87 = 187.5

CORRECTION_FILE_AMP = os.path.join(PATH_DIR, 'Correction_Amplitude.npz') #TODO: put a flag in generateWaveForm for Rb vs Rb87!
CORRECTION_FILE_FREQ = os.path.join(PATH_DIR, 'Correction_Frequency.npz')


class WaveForm():

	def __init__(self, duration=FULLWAVEFORMDURATION,
				 carrier_frequency=CARRIERFREQUENCY,
				 amplitudeScaling=1, light_shift=0,
				 resonant_detuning=0):
		self._duration = duration  # in us
		if self._duration > FULLWAVEFORMDURATION:
			raise Exception('Cannot define waveforms longer than %g us!'%(FULLWAVEFORMDURATION))
		self.carrier_frequency = carrier_frequency
		self.light_shift = light_shift
		self.resonant_detuning = resonant_detuning
		self.timeGrid = self.getWaveFormTimeGrid()
		self.amplitudeScaling = amplitudeScaling

	def getWaveFormTimeGrid(self):
		"""Set up the physical time grid the waveforms live on"""
		grid = np.arange(0, self._duration, SAMPLESTEP)
		return grid

	def setFrequencyProfile(self, freqFunc, *args, **kwargs):
		"""Includes AOM factor accounting for double pass and diffraction order sign"""
		self.frequencyProfile = AOMFACTOR*freqFunc(self.timeGrid, *args, **kwargs)


	def setAmplitudeProfile(self, ampFunc, *args, **kwargs):
		self.amplitudeProfile = ampFunc(self.timeGrid, *args, **kwargs)


	def setPhaseProfile(self, phaseFunc, *args, **kwargs):
		self.phaseProfile = phaseFunc(self.timeGrid, *args, **kwargs)


	def correct_amplitude(self, amp):
		"""
		Read out the amplitude calibration file and scale the waveform
		amplitude profile accordingly

		Parameters :
		------------
		amp : array-like
			Amplitude profile
		"""
		try:
			CorrData = np.load(CORRECTION_FILE_AMP)
			A = CorrData['A']
			CORR = CorrData['CORR']
			# print("A:", A[0:10])
			# print("CORR:", CORR[0:10])
		except Exception as e:
			A = np.array([0.1, 0.5, 0.9])
			CORR = np.array([0, 0, 0])

		A = np.concatenate([[0], A, [1]])
		CORR = np.concatenate([[0], CORR, [0]])

		corrFunc = interp1d(A, CORR)
		return amp + corrFunc(amp)


	def correct_for_detuning(self, f, amp):
		"""
		Read out the detuning calibration file and scale the waveform
		amplitude profile accordingly

		Parameters :
		------------
		f : array-like
			Detuning profile
		amp : array-like
			Amplitude profile
		"""
		try:
			CorrData = np.load(CORRECTION_FILE_FREQ)
			det = CorrData['det']
			CORR = CorrData['CORR']
		except:
			det = np.array([-20, 0, 20])
			CORR = np.array(len(det)*[1./AMPLITUDE_SCALING])

		det = np.concatenate([[-50], det, [50]])
		CORR = np.concatenate([[1./AMPLITUDE_SCALING], CORR, [1./AMPLITUDE_SCALING]])

		corrFunc = interp1d(det, CORR)
		### What's this factor of 2 again? Something about AOM double pass? ###
		newAmplitude = np.clip(corrFunc(2*f)*amp, a_min=0, a_max=1)
		return self.correct_amplitude(newAmplitude)


	def correctLightShift(self, amp):
		"""
		Correct the detuning by a scaling factor set by the light shift input
		field

		Parameters :
		------------
		amp : array-like
			Amplitude profile
		"""
		#return (1-amp)*self.light_shift ### Use (1-amp)*self for blue intermediate detuning
		return -(1-amp)*self.light_shift ### Use -(1-amp)*self for red intermediate detuning


	def generateWaveForm(self, correct_amplitude=False,
						 correct_for_detuning=False, correctLightShift=False,
						 addResonantDetuning=False):
		"""
		Using the frequency, amplitude and phase profile attributes, create an
		array of the full waveform in the time domain

		Parameters :
		------------
		correct_amplitude : bool
			Whether or not to apply AOM amplitude correction
		correct_for_detuning : bool
			Whether or not to apply AOM frequency calibration
		correctLightShift : bool
			Whether or not to apply AOM frequency correction based on the light
			amplitude
		addResonantDetuning : bool
			Whether or not to add the resonant detuning from the GUI. This is not
			always desirable, e.g. for the default carrier wave used outside
			sequences for power stabilisation.
		"""
		self.waveForm = np.zeros(len(self.timeGrid), dtype=int16)
		t = self.timeGrid
		if hasattr(self, 'frequencyProfile'):
			f = self.frequencyProfile
		else:
			f = np.zeros(len(t))
			self.frequencyProfile = f

		if addResonantDetuning:
			f += AOMFACTOR*self.resonant_detuning

		if hasattr(self, 'amplitudeProfile'):
			A = self.amplitudeProfile
			df = AOMFACTOR * self.correctLightShift(A) # "A" shouldn't contain amplitudeScaling yet
			if correct_amplitude:
				if correct_for_detuning:
					A = self.correct_for_detuning(f, A*self.amplitudeScaling)
				else:
					A = self.correct_amplitude(A*self.amplitudeScaling)
			else:
				A *= self.amplitudeScaling
			if correctLightShift:
				f = f + df
		else:
			A = np.zeros(len(t))
			self.amplitudeProfile = A

		if hasattr(self, 'phaseProfile'):
			phi = self.phaseProfile
		else:
			phi = np.zeros(len(t))
			self.phaseProfile = phi

		### Now offset frequency by carrier frequency ###
		freq = f + self.carrier_frequency

		###########################################################
		### This is the actual full waveform in the time domain ###
		###########################################################

		# Phase phi is divided by 2 due to the double pass
		self.waveForm[:len(t)] =\
			np.array(ARRAYMAXVALUE * A *\
			np.cos(2*np.pi * (np.cumsum(freq*SAMPLESTEP)-freq[0]*SAMPLESTEP + (phi/2.0))),
					 dtype=int16)

		#np.savetxt(os.path.join(PATH_DIR, "WaveformV4_%s.txt"%tt), self.waveForm[:len(t)])
		#np.savetxt('pulseseq.Rb87v',self.waveForm[:len(t)],delimiter = ',')
		#np.savetxt(os.path.join(PATH_DIR, "WaveformV4_%s.txt"%tt), self.waveForm[:len(t)])



class WaveFormSegment():
	"""This is an object that gets called for parsing AWG command strings"""

	def __init__(self):
		self.frequencyDict = {}
		self.amplitudeDict = {}
		self.phaseDict = {}
		self.ignore = False

	def isEmpty(self):
		if self.frequencyDict or self.amplitudeDict or self.phaseDict:
			return False
		else:
			return True


class WaveFormHandler():

	def __init__(self):

		self.profileNames = self.getWaveFormProfiles()
		self.profilesWithArgs = {}
		for prof in self.profileNames:
			self.profilesWithArgs[prof] = self.getWaveFormArguments(WaveFormProfile, prof)






	def getWaveFormProfiles(self):
		"""Get list of class method names. Specifically, take the
		"WaveFormProfile" class and extract all waveform names from it.
		This is used to make a selector for waveform types in the GUI.

		Returns:
		--------
		list
			A list of waveform names as strings
		"""
		funcNames = [i[0] for i in inspect.getmembers(WaveFormProfile, inspect.isfunction)]
		if '__init__' in funcNames:
			funcNames.pop(funcNames.index('__init__'))
		return funcNames


	def getWaveFormArguments(self, obj, func):
		"""Get the arguments of a class method.
		This is used to generate a list of waveform parameters in the GUI
		that can be set manually.

		Parameters:
		-----------
		obj : class
			The class name that contains the functions in question
		func : string
			The name of the class method

		Returns:
		--------
		dict
			A dictionary of arguments with their default values
		"""
		args, varargs, varkw, defaults, kwonlyargs, kwonlydefaults, annotations = inspect.getfullargspec(getattr(obj, func))
		if 'self' in args:
			args.pop(args.index('self'))

		if 't' in args:
			args.pop(args.index('t'))

		if defaults == None:
			len_defaults = 0
		else:
			len_defaults = len(defaults)

		argsWithoutDefaults = args[:len(args)-len_defaults]
		dictWithoutDefaults = dict(zip(argsWithoutDefaults, len(argsWithoutDefaults)*['']))
		argDict = dictWithoutDefaults.copy()

		if defaults != None:
			# Get dictionary of all arguments with a default value
			dictWithDefaults = dict(zip(reversed(args), reversed(defaults)))

			# Merge the two
			argDict.update(dictWithDefaults)

		return argDict


	def parseAWGCommandString(self, command):
		"""Converts a network command string into dictionaries
		Also handles the ordering of functions

		Parameters:
		-----------
		command : string
			Command string that is transmitted over ethernet

		Returns:
		--------
		frequency_dict : dictionary
			Dictionary with frequency profile name and parameters with values
		amplitude_dict : dictionary
			Dictionary with amplitude profile name and parameters with values
		phase_dict : dictionary
			Dictionary with phase profile name and parameters with values
		"""

		segments = [WaveFormSegment(), WaveFormSegment(), WaveFormSegment()]

		tokens = [x.split('=') for x in command.split('\n') if len(x) > 0]
		mw_delay = None
		mw_duration = None
		currentSegment = 0
		currentDict = {}
		for token in tokens:
			if token[0] == MW_DELAY_KEYWORD:
				mw_delay = float(token[1])
			if token[0] == MW_DURATION_KEYWORD:
				mw_duration = float(token[1])
			if token[0] == IGNORE_KEYWORD:
				## If we decide to ignore a segment, then don't explicitly
				## declare a new one, default to the next segment
				currentSegment = int(token[1])-1
				segments[currentSegment].ignore = True
				currentSegment += 1
				continue
			if token[0] == SEGMENT_KEYWORD:
				currentSegment = int(token[1])-1
				continue
			if token[0] == FREQUENCY_FUNCTION_KEYWORD:
				currentDict = segments[currentSegment].frequencyDict
			if token[0] == AMPLITUDE_FUNCTION_KEYWORD:
				currentDict = segments[currentSegment].amplitudeDict
			if token[0] == PHASE_FUNCTION_KEYWORD:
				currentDict = segments[currentSegment].phaseDict

			if not token[0].startswith('SOFTRESET'):
				currentDict[token[0].strip()] = token[1].strip()

		return segments, mw_delay, mw_duration


	def processFrequencyParams(self, waveForm, frequencyDict):
		waveFormProfile = WaveFormProfile()

		# Get the function name
		freqFuncName = frequencyDict[FREQUENCY_FUNCTION_KEYWORD]
		freqFunc = getattr(waveFormProfile, freqFuncName)

		# Get a dictionary of the function arguments
		freqArgs = {k: float(v) for k, v in frequencyDict.items() \
					if k not in FREQUENCY_FUNCTION_KEYWORD \
					and k not in SPECIAL_FUNCTION_KEYWORDS}

		waveForm.setFrequencyProfile(freqFunc, **freqArgs)

		if "delay" in frequencyDict.keys():
			delay = float(frequencyDict["delay"])
			# If delay==0: Do nothing.
			if delay:
				nPointsDelay = int(round(delay/SAMPLESTEP))
				initialFrequency = waveForm.frequencyProfile[0]
				waveForm.frequencyProfile = np.concatenate([initialFrequency*np.ones(nPointsDelay),
															waveForm.frequencyProfile[:-nPointsDelay]])

		if "tQuench" in frequencyDict.keys():
			tQuench = float(frequencyDict["tQuench"])
			nPointsQuench = int(round(tQuench/SAMPLESTEP))
			if "fQuench" in frequencyDict.keys():
				fQuench = float(frequencyDict["fQuench"])
			else:
				fQuench = 0
			waveForm.frequencyProfile[nPointsQuench:] = AOMFACTOR*fQuench

		if "tQuench2" in frequencyDict.keys():
			tQuench2 = float(frequencyDict["tQuench2"])
			nPointsQuench2 = int(round(tQuench2/SAMPLESTEP))
			if "fQuench2" in frequencyDict.keys():
				fQuench2 = float(frequencyDict["fQuench2"])
			else:
				fQuench2 = 0
			waveForm.frequencyProfile[nPointsQuench2:] = AOMFACTOR*fQuench2


	def processAmplitudeParams(self, waveForm, amplitudeDict):
		waveFormProfile = WaveFormProfile()

		ampFuncName = amplitudeDict[AMPLITUDE_FUNCTION_KEYWORD]
		ampFunc = getattr(waveFormProfile, ampFuncName)
		ampArgs = {k: float(v) for k, v in amplitudeDict.items() \
				   if k not in AMPLITUDE_FUNCTION_KEYWORD \
				   and k not in SPECIAL_FUNCTION_KEYWORDS}

		waveForm.setAmplitudeProfile(ampFunc, **ampArgs)


		if "delay" in amplitudeDict.keys():
			delay = float(amplitudeDict["delay"])
			nPointsDelay = int(round(delay/SAMPLESTEP))
			waveForm.amplitudeProfile = np.concatenate([np.zeros(nPointsDelay), \
					waveForm.amplitudeProfile[:len(waveForm.amplitudeProfile)-nPointsDelay]])

		if "tQuench" in amplitudeDict.keys() and "quenchDuration" in amplitudeDict.keys():
			tQuench = float(amplitudeDict["tQuench"])
			quenchDuration = float(amplitudeDict["quenchDuration"])
			nPointsQuench = int(round(tQuench/SAMPLESTEP))
			nPointsDuration = int(round(quenchDuration/SAMPLESTEP))

			if "quenchAmplitude" in amplitudeDict.keys():
				quenchAmplitude = float(amplitudeDict["quenchAmplitude"])
			else:
				quenchAmplitude = 1.0
			waveForm.amplitudeProfile[nPointsQuench: nPointsQuench + nPointsDuration] = quenchAmplitude

		if "tQuench2" in amplitudeDict.keys() and "quenchDuration2" in amplitudeDict.keys():
			tQuench2 = float(amplitudeDict["tQuench2"])
			quenchDuration2 = float(amplitudeDict["quenchDuration2"])
			nPointsQuench2 = int(round(tQuench2/SAMPLESTEP))
			nPointsDuration2 = int(round(quenchDuration2/SAMPLESTEP))

			if "quenchAmplitude2" in amplitudeDict.keys():
				quenchAmplitude2 = float(amplitudeDict["quenchAmplitude2"])
			else:
				quenchAmplitude2 = 1.0
			waveForm.amplitudeProfile[nPointsQuench2: nPointsQuench2 + nPointsDuration2] = quenchAmplitude2

		if "cutoffTime" in amplitudeDict.keys():
			cutoffTime = float(amplitudeDict["cutoffTime"])
			nPointsCutoff = int(round(cutoffTime/SAMPLESTEP))
			waveForm.amplitudeProfile[nPointsCutoff:] = 0


	def processPhaseParams(self, waveForm, phaseDict):
		waveFormProfile = WaveFormProfile()

		phaseFuncName = phaseDict[PHASE_FUNCTION_KEYWORD]
		phaseFunc = getattr(waveFormProfile, phaseFuncName)
		phaseArgs = {k: float(v) for k, v in phaseDict.items() \
					 if k not in PHASE_FUNCTION_KEYWORD \
					 and k not in SPECIAL_FUNCTION_KEYWORDS}

		waveForm.setPhaseProfile(phaseFunc, **phaseArgs)

		if "delay" in phaseDict.keys():
			delay = float(phaseDict["delay"])
			nPointsDelay = int(round(delay/SAMPLESTEP))
			waveForm.phaseProfile = np.concatenate([np.zeros(nPointsDelay),
													waveForm.phaseProfile[:-nPointsDelay]])


	def readInWaveFormFile(self, filename):
		f = np.loadtxt(str(filename))   # Requires spaces as delimiters
		time = f[:, 0]
		Om = f[:, 1]
		Det = f[:, 2]
		try:
			Phi = f[:, 3]
		except:
			Phi = np.zeros(len(time))
		return time, Om, Det, Phi


	def getAmpFromOmega(self, omega, omega0):
		omega_norm = omega / float(omega0)
		amplitude = omega_norm**2
		return amplitude


	def getWaveFormFromFile(self, f, omega0, delta0, light_shift):
		t, Om, Det, Phi = self.readInWaveFormFile(f)
		duration = t[-1]

		# Small hack to avoid segment becoming less than 192 samples
		if duration < 0.2:
			t = np.concatenate([t, np.array([duration + 0.001, duration + 0.2])])
			duration = t[-1]
			Om = np.concatenate([Om, np.array([0, 0])])
			Det = np.concatenate([Det, np.array([Det[-1], Det[-1]])])
			Phi = np.concatenate([Phi, np.array([Phi[-1], Phi[-1]])])

		A = self.getAmpFromOmega(Om, omega0)
		A = interp1d(t, A)
		delta = interp1d(t, Det)
		phi = interp1d(t, Phi)

		waveForm = WaveForm(duration=duration,
							amplitudeScaling=AMPLITUDE_SCALING,
							light_shift=light_shift,
							resonant_detuning=delta0)
		waveForm.setAmplitudeProfile(A)
		waveForm.setFrequencyProfile(delta)
		waveForm.setPhaseProfile(phi)

		waveForm.generateWaveForm(correct_amplitude=True,
								  correct_for_detuning=True,
								  correctLightShift=True,
								  addResonantDetuning=True)
		return waveForm


	def trimWaveForm(self, waveForm, min_trim_length=192):#, include_mw_pulse=False,
					 # mw_delay=0, mw_duration=0):
		"""
		Trim all trailing zeros

		Parameters :
		------------
		waveForm : WaveForm() object
		min_trim_length : integer
			Minimum size of remaining wave in samples
		"""

		if hasattr(waveForm, 'amplitudeProfile'):
			trim_length = max(len(np.trim_zeros(waveForm.amplitudeProfile, 'b')), min_trim_length)
		else:
			trim_length  = min_trim_length

		if hasattr(waveForm, 'amplitudeProfile'):
			waveForm.amplitudeProfile = waveForm.amplitudeProfile[:trim_length]
		if hasattr(waveForm, 'frequencyProfile'):
			waveForm.frequencyProfile = waveForm.frequencyProfile[:trim_length]
		if hasattr(waveForm, 'phaseProfile'):
			waveForm.phaseProfile = waveForm.phaseProfile[:trim_length]

		waveForm.timeGrid = waveForm.timeGrid[:trim_length]
		waveForm.waveForm = waveForm.waveForm[:trim_length]
		waveForm._duration = trim_length * SAMPLESTEP


class WaveFormProfile():

	def __init__(self):
		pass

	# Bunch of decorators to build up the list of profiles
	def frequency_profile(profile):
		return profile

	def amplitude_profile(profile):
		return profile

	def phase_profile(profile):
		return profile




##############################
##### FREQUENCY PROFILES #####
##############################

	@frequency_profile
	def fixedFrequency(self, t, detuning):
		"""0.*t used to produce an array of 0s of the right shape (in case t is an array)"""
		return detuning + 0.*t


	@frequency_profile
	def linearSweep(self, t, time, fMin, fMax):
		nPoints = int(round(time/SAMPLESTEP))
		sweep = fMax + 0.*t
		sweep[:nPoints] = ((fMax-fMin)/time * t[:nPoints] + fMin)
		return sweep

	@frequency_profile
	def detuningPulse(self, t, f1, f2, t1, t2):
		sweep = 0.0 * t
		sweep[:] = f1

		nPointsStart = int(round(t1 / SAMPLESTEP))
		nPointsEnd = int(round(t2 / SAMPLESTEP))
		sweep[nPointsStart:nPointsEnd] = f2

		return sweep

	@frequency_profile
	def piecewiseLinear(self, t, time1, time2, time3, fMin, fMax, f1,f2, sweepBack = 0, logTime1 = 0, logTime2 = 0, logTime3=0):
		if logTime1 == 1:
			time1 = 2.0 ** time1

		if logTime2 == 1:
			time2 = 2.0 ** time2

		if logTime3 == 1:
			time3 = 2.0 ** time3

		nPoints1 = int(round(time1/SAMPLESTEP))
		nPoints2 = int(round(time2/SAMPLESTEP))
		nPoints3 = int(round(time3/SAMPLESTEP))

		sweep = (fMax*(sweepBack==0) + fMin*(sweepBack==1))*np.ones(t.shape)

		sweep[:nPoints1] = ((f1-fMin)/(time1) * t[:nPoints1] + fMin)
		sweep[nPoints1:nPoints1+nPoints2] = ((f2-f1)/(time2) * t[:nPoints2] + f1)
		sweep[nPoints1+nPoints2:nPoints1+nPoints2+nPoints3] = ((fMax-f2)/(time3) * t[:nPoints3] + f2)

		if sweepBack:
			sweep[nPoints1+nPoints2+nPoints3:nPoints1+nPoints2+2*nPoints3] = ((fMax-f2)/(time3) * t[:nPoints3] - fMax)
			sweep[nPoints1+nPoints2+2*nPoints3:nPoints1+2*nPoints2+2*nPoints3] = ((f2-f1)/(time2) * t[:nPoints2] - f2)
			sweep[nPoints1+2*nPoints2+2*nPoints3:2*nPoints1+2*nPoints2+2*nPoints3] = ((f1-fMin)/(time1) * t[:nPoints1] - f1)

		return sweep

	@frequency_profile
	def smoothPiecewiseLinear(self, t, time1, time2, time3, fMin, fMax, f1,f2, sweepBack = 0, logTime1 = 0, logTime2 = 0, logTime3=0, tau = 0):
		#Added by S. Ebadi 20201-02-14 to smoothen the frequency profile using a gaussian filter of width tau ns
		#edges are handled by proper padding (edge mode) to ensure convolutions are operating without edge effects
		if logTime1 == 1:
			time1 = 2.0 ** time1

		if logTime2 == 1:
			time2 = 2.0 ** time2

		if logTime3 == 1:
			time3 = 2.0 ** time3

		nPoints1 = int(round(time1/SAMPLESTEP))
		nPoints2 = int(round(time2/SAMPLESTEP))
		nPoints3 = int(round(time3/SAMPLESTEP))

		sweep = (fMax*(sweepBack==0) + fMin*(sweepBack==1))*np.ones(t.shape)

		sweep[:nPoints1] = ((f1-fMin)/(time1) * t[:nPoints1] + fMin)
		sweep[nPoints1:nPoints1+nPoints2] = ((f2-f1)/(time2) * t[:nPoints2] + f1)
		sweep[nPoints1+nPoints2:nPoints1+nPoints2+nPoints3] = ((fMax-f2)/(time3) * t[:nPoints3] + f2)

		if sweepBack:
			sweep[nPoints1+nPoints2+nPoints3:nPoints1+nPoints2+2*nPoints3] = ((fMax-f2)/(time3) * t[:nPoints3] - fMax)
			sweep[nPoints1+nPoints2+2*nPoints3:nPoints1+2*nPoints2+2*nPoints3] = ((f2-f1)/(time2) * t[:nPoints2] - f2)
			sweep[nPoints1+2*nPoints2+2*nPoints3:2*nPoints1+2*nPoints2+2*nPoints3] = ((f1-fMin)/(time1) * t[:nPoints1] - f1)


		if tau == 0:
			return sweep
		else:
			totalTime = len(sweep)*SAMPLESTEP
			t = np.arange(len(sweep))*SAMPLESTEP
			t_conv = t - np.max(t)/2 # for centering the convolution envelope

			gauss_conv = np.exp(- (t_conv/(2*tau))**2)
			gauss_conv /= np.sum(gauss_conv)

			pad_fac = 2
			sweep_padded = np.pad(sweep, np.int(pad_fac*sweep.shape[0]/2), mode = 'edge')
			gauss_conv_padded = np.pad(gauss_conv, np.int((pad_fac-1)*gauss_conv.shape[0]/2), mode = 'edge')

			sweep_convolved = np.convolve(sweep_padded, gauss_conv_padded, mode = 'valid')
			sweep_convolved = sweep_convolved[:-1] #this last bit is needed to match the array sizes
			#print("length of sweep convolved: %i"%(len(sweep_convolved)))
			return sweep_convolved


	@frequency_profile
	def cubiRb87weep(self, t, t0, a, b, d=0, fMin=-20, fMax=20):
		sweep = (a*(t-t0)**3 + b*(t-t0) + d)
		sweep = np.clip(sweep, fMin, fMax)
		return sweep


	@frequency_profile
	def tangentSweep(self, t, t0, a, b, d=0, fMin=-20, fMax=20):
		argTan = b*(t-t0)
		argTan = np.clip(argTan, -0.5*np.pi, 0.5*np.pi)
		sweep = (a*np.tan(argTan) + d)
		sweep = np.clip(sweep, fMin, fMax)
		return sweep

	@frequency_profile
	def frequencyModulation(self, t, f_mod, delta0, delta_mod, omega0=None):
		"""If omega0 is defined, everything is given in units of that value"""
		if omega0:
			delta0 *= omega0
			f_mod *= omega0
			delta_mod *= omega0
		sweep = delta0 + delta_mod*np.cos(2 * np.pi * f_mod * t)
		return sweep

	@frequency_profile
	def splineSweep(self, t, tTotal, tInf, fMin, fMax, fInf, slope,
					midT=0.05, kind=0, fTurnaround=100, fTurnOff=100):
		""" need scipy.interpolate.interp1d
			We give five points and interpolate using a 'kind' (say cubic) function between them.
			tInf: time of inflection during the pulse. Note that this is not referenced to tTotal!!
			fMin: minimum frequency value (considered at the beginning)
			fMax: max freq (for end)
			fInf: where the inflection happens
			slope: slope at the inflection point Freqs/Time units
			midT: the time difference from tInf to next point for spline interpolation
		"""

		# Choice of interpolation type
		kinds = {0: "cubic",
				 1: "linear",
				 }

		tLocal = np.copy(t)

		nPoints = int(round(tTotal/SAMPLESTEP))

		#implement the frequency slope
		midF = slope * midT


		#create the five points in time and frequency
		tPoints1 = np.array([0., tInf-midT, tInf, tInf+midT, tTotal])# + tDelay
		fPoints1 = np.array([fMin, fInf-midF, fInf, fInf+midF, fMax])
		fInterp1 = interp1d(tPoints1, fPoints1, kind=kinds[kind],
							bounds_error=False, fill_value=(fMin, fMax))

		# if fTurnaround > fMax:
		#     fTurnaround = fMax

		# turnaroundIndex = np.searchsorted(fInterp1(tLocal[:nPoints]), fTurnaround)

		# nPoints = int(turnaroundIndex)

		if fTurnOff > fMax:
			fTurnOff = fMax

		turnOffIndex = np.searchsorted(fInterp1(tLocal[:nPoints]), fTurnOff)

		nPoints = int(turnOffIndex)

		# fInterp1 = fInterp1[:turnaroundIndex]
		sweep = np.ones(len(tLocal))
		sweep[:nPoints] = fInterp1(tLocal[:nPoints])
		sweep[nPoints:] = fTurnOff

		return sweep

	@frequency_profile
	def splineSweepQuench(self, t, tTotal, tInf, fMin, fMax, fInf, slope, quenchFreq,
						width2=0, midT=0.05, kind=0, fTurnaround=100, fTurnOff=100, holdTime=0):
		""" need scipy.interpolate.interp1d
			We give five points and interpolate using a 'kind' (say cubic) function between them.
			tInf: time of inflection during the pulse. Note that this is not referenced to tTotal!!
			fMin: minimum frequency value (considered at the beginning)
			fMax: max freq (for end)
			fInf: where the inflection happens
			slope: slope at the inflection point Freqs/Time units
			midT: the time difference from tInf to next point for spline interpolation
		"""

		# Choice of interpolation type
		kinds = {0: "cubic",
				 1: "linear",
				 }

		tLocal = np.copy(t)

		nPoints = int(round(tTotal/SAMPLESTEP))
		nPoints_width2 = int(round(width2/SAMPLESTEP))
		nPoints_hold = int(round(holdTime/SAMPLESTEP))
		# nPoints_quench = int(round(quenchDur/SAMPLESTEP))

		#implement the frequency slope
		midF = slope * midT


		#create the five points in time and frequency
		tPoints1 = np.array([0., tInf-midT, tInf, tInf+midT, tTotal])# + tDelay
		fPoints1 = np.array([fMin, fInf-midF, fInf, fInf+midF, fMax])
		fInterp1 = interp1d(tPoints1, fPoints1, kind=kinds[kind],
							bounds_error=False, fill_value=(fMin, fMax))

		# if fTurnaround > fMax:
		#     fTurnaround = fMax

		# turnaroundIndex = np.searchsorted(fInterp1(tLocal[:nPoints]), fTurnaround)

		# nPoints = int(turnaroundIndex)

		if fTurnOff > fMax:
			fTurnOff = fMax

		turnOffIndex = np.searchsorted(fInterp1(tLocal[:nPoints]), fTurnOff)

		nPoints = int(turnOffIndex)

		# fInterp1 = fInterp1[:turnaroundIndex]
		sweep = np.ones(len(tLocal))
		sweep[:nPoints] = fInterp1(tLocal[:nPoints])
		sweep[nPoints:nPoints+nPoints_hold+nPoints_width2] = fTurnOff
		sweep[nPoints+nPoints_hold+nPoints_width2:] = quenchFreq

		return sweep

	@frequency_profile
	def equalSteps(self, t, tTotal, numSteps, fMin=-20, fMax=20):
		tLocal = np.copy(t)
		nPoints = int(round(tTotal/SAMPLESTEP))
		sweep = np.ones(len(tLocal))
		#print(len(sweep))

		stepDuration = int(nPoints/numSteps)
		detunings = np.linspace(fMin,fMax,numSteps)

		for stepIndex in np.arange(numSteps, dtype=int):
			sweep[stepIndex*stepDuration:(stepIndex+1)*stepDuration] = detunings[stepIndex]

		sweep[nPoints:] = fMax

		return sweep


##############################
##### AMPLITUDE PROFILES #####
##############################

	@amplitude_profile
	def fixedAmplitude(self, t, A=1.):

		pulse = A*np.ones(len(t))
		return pulse


	@amplitude_profile
	def RabiPulse(self, t, time, A=1.):

		nPoints = int(round(time/SAMPLESTEP))

		pulse = np.zeros(len(t))
		pulse[:nPoints+1] = A
		if time == 0:
			###Silly hack to get rid of one stray sample that is set to 1
			pulse[0] = 0
		return pulse


	@amplitude_profile
	def controlledSpinEcho(self, t, t_pi_half, t_pi, t_gap, N_pi=1, A=1.):

		N_pi = int(N_pi) # Enforce N_pi is integer

		nPoints_halfPi = int(round(t_pi_half/SAMPLESTEP))
		nPoints_pi = int(round(t_pi/SAMPLESTEP))
		nPoints_gap = int(round(t_gap/SAMPLESTEP))

		# Specify a list of steps and take cumulative sum
		# in order to get the indices where a transition happens
		step_list = [0, nPoints_halfPi]              # Pi/2
		step_list += N_pi*[nPoints_gap, nPoints_pi]  # Multiple pi pulses
		step_list += [nPoints_gap, nPoints_halfPi]   # Pi/2 pulse

		step_list = np.cumsum(step_list)
		pulse = np.zeros(len(t), dtype=np.float64)

		# val will be the amplitude values
		val = 1
		for i in range(1, len(step_list + 2)):
			pulse[step_list[i-1] + (1-val): step_list[i]+val] = val
			# The (1-val) and +val are there to ensure that the pulse-on-time
			# is exactly as specified
			val += 1; val %= 2  #Switch val from 1 to 0 and vice versa

		pulse = pulse * A
		return pulse


	@amplitude_profile
	def twinky(self, t, time, width, time2=0, width2=-1, A=1.):

		if width2 < 0:
			width2 = width
		time = time + time2

		pulse = np.ones(len(t), dtype=np.float64)
		mask = t < width
		pulse[mask] = 1.0*t[mask]/width

		mask = t + width2 > time
		pulse[mask] = np.clip(-(t[mask]-time)/width2, 0, 1) # Restrict to non-negative amplitudes

		pulse *= A

		return pulse


	@amplitude_profile
	def twinkyCos(self, t, time, exponent=12):

		pulse = np.ones(len(t), dtype=np.float64)
		pulse = ((1. - np.cos(np.pi*t/time)**exponent)**2.)*(t < time)
		return pulse


	@amplitude_profile
	def twinkyOmega(self, t, time, width, width2=-1, A=1):

		if width2 < 0:
			width2 = width

		nPoints_time = int(round(time/SAMPLESTEP))
		nPoints_width = int(round(width/SAMPLESTEP))
		nPoints_width2 = int(round(width2/SAMPLESTEP))

		pulse = np.ones(len(t), dtype=np.float64)
		pulse[:nPoints_width] = (t[:nPoints_width]/width)**2
		pulse[nPoints_time-nPoints_width2:nPoints_time] = (1-t[:nPoints_width2]/width2)**2
		pulse[nPoints_time:] = 0

		pulse *= A

		return pulse

	@amplitude_profile
	def twinkyOmegaTurnOff(self, t, time, width, tInf, fMin, fMax, fInf, slope, quenchA=1, quenchDur=0, width2=-1, midT=0.05, fTurnOff=100, A=1, holdTime=0):

		if width2 < 0:
			width2 = width

		# Choice of interpolation type
		kinds = {0: "cubic",
				 1: "linear",
				 }

		tLocal = np.copy(t)

		nPoints = int(round(time/SAMPLESTEP))

		# implement the frequency slope
		midF = slope * midT

		#create the five points in time and frequency
		tPoints1 = np.array([0., tInf-midT, tInf, tInf+midT, time])# + tDelay
		fPoints1 = np.array([fMin, fInf-midF, fInf, fInf+midF, fMax])
		fInterp1 = interp1d(tPoints1, fPoints1, kind=kinds[0],
							bounds_error=False, fill_value=(fMin, fMax))

		if fTurnOff > fMax:
			fTurnOff = fMax

		turnOffIndex = np.searchsorted(fInterp1(tLocal[:nPoints]), fTurnOff)

		nPoints_time = int(turnOffIndex)

		nPoints_width = int(round(width/SAMPLESTEP))
		nPoints_width2 = int(round(width2/SAMPLESTEP))
		nPoints_quench = int(round(quenchDur/SAMPLESTEP))
		nPoints_hold = int(round(holdTime/SAMPLESTEP))

		pulse = np.ones(len(t), dtype=np.float64)
		pulse[:nPoints_width] = (t[:nPoints_width]/width)**2
		pulse[nPoints_width+nPoints_time:nPoints_width+nPoints_time+nPoints_hold] = 0
		pulse[nPoints_time+nPoints_width:nPoints_time+nPoints_width+nPoints_width2] = (1-t[:nPoints_width2]/width2)**2
		pulse[nPoints_width+nPoints_time+nPoints_hold+nPoints_width2:nPoints_width+nPoints_time+nPoints_hold+nPoints_width2+nPoints_quench] = quenchA/A
		pulse[nPoints_width+nPoints_time+nPoints_hold+nPoints_width2+nPoints_quench:] = 0

		pulse *= A

		return pulse


	@amplitude_profile
	def twinkyOmega_gaussian(self, t, time, width, width2=-1, pulse_gap=0,
							 pulse_width=1, area=0):

		if width2 < 0:
			width2 = width

		nPoints_time = int(round(time/SAMPLESTEP))
		nPoints_width = int(round(width/SAMPLESTEP))
		nPoints_width2 = int(round(width2/SAMPLESTEP))

		pulse = np.ones(len(t), dtype=np.float64)
		pulse[:nPoints_width] = (t[:nPoints_width]/width)**2
		pulse[nPoints_time-nPoints_width2:nPoints_time] = (1-t[:nPoints_width2]/width2)**2
		pulse[nPoints_time:] = 0

		# Gaussian part (IN RABI FREQUENCY, NOT INTENSITY)
		t0 = time + pulse_gap + pulse_width/2.0
		num_sigma = 4

		sigma = float(pulse_width)/num_sigma

		area0 = 0.9545 # Area in normalized Gaussian distribution out to +/- 2 sigma

		prefactor = 1.0 / (sigma * np.sqrt(2.0*np.pi))
		offset = prefactor * np.exp(-((pulse_width/2.0)/sigma)**2.0 / 2.0)
		offset_loss = offset * pulse_width # 'Missing' area from pulse due to offset

		revised_area = area0 - offset_loss

		amplitude = area / revised_area

		nPoints_initial_pulse = int(round((t0-pulse_width/2)/SAMPLESTEP))
		nPoints_pulseWidth = int(round(pulse_width/SAMPLESTEP))
		ts = t[nPoints_initial_pulse:
			   nPoints_initial_pulse + nPoints_pulseWidth]
		pulse[nPoints_initial_pulse:nPoints_initial_pulse+nPoints_pulseWidth] =\
				(amplitude * (prefactor * np.exp(-((ts-t0)/sigma)**2.0 / 2.0) - offset))**2
		pulse[pulse > 1.0] = 1.0 # Cap at 1.0

		return pulse

	@amplitude_profile
	def twinkyOmega_square(self, t, time, width, width2=-1, pulse_gap=0,
							 pulse_width=1, pulse_amplitude=0):

		if width2 < 0:
			width2 = width

		nPoints_time = int(round(time/SAMPLESTEP))
		nPoints_width = int(round(width/SAMPLESTEP))
		nPoints_width2 = int(round(width2/SAMPLESTEP))

		pulse = np.ones(len(t), dtype=np.float64)
		pulse[:nPoints_width] = (t[:nPoints_width]/width)**2
		pulse[nPoints_time-nPoints_width2:nPoints_time] = (1-t[:nPoints_width2]/width2)**2
		pulse[nPoints_time:] = 0

		# Gaussian part (IN RABI FREQUENCY, NOT INTENSITY)
		nPointsSquarePulse = int(round(pulse_width / SAMPLESTEP))
		nPointsPulseGap = int(round(pulse_gap / SAMPLESTEP))
		pulse[nPoints_time + nPointsPulseGap : nPoints_time + nPointsPulseGap + nPointsSquarePulse] = pulse_amplitude

		return pulse


	@amplitude_profile
	def TwoPulses(self, t, time1, gap, time2, A=1):
		numPoints1 = int(round(time1/SAMPLESTEP))
		numPointsGap = int(round(gap/SAMPLESTEP))
		numPoints2 = int(round(time2/SAMPLESTEP))

		# Specify a list of steps and take cumulative sum
		# in order to get the indices where a transition happens
		stepList = [0,numPoints1,numPointsGap,numPoints2]
		stepList = np.cumsum(stepList)
		pulseSeq = np.zeros(len(t), dtype=np.float64)

		# VAL will be the amplitude values
		VAL = 1
		for i in range(1,len(stepList+2)):
			pulseSeq[stepList[i-1]+(1-VAL):stepList[i]+VAL] = VAL
			# The (1-VAL) and +Val are there to ensure that the pulse-on-time
			# is exactly as specified
			VAL+=1; VAL%=2  #Switch VAL from 1 to 0 and vice versa

		pulseSeq *= A
		return pulseSeq

	@amplitude_profile
	def TwoPulses_varA(self, t, time1, gap, time2, A1=1, A2=1):
		numPoints1 = int(round(time1/SAMPLESTEP))
		numPointsGap = int(round(gap/SAMPLESTEP))
		numPoints2 = int(round(time2/SAMPLESTEP))

		# Specify a list of steps and take cumulative sum
		# in order to get the indices where a transition happens
		stepList = [0,numPoints1,numPointsGap,numPoints2]
		stepList = np.cumsum(stepList)
		pulseSeq = np.zeros(len(t), dtype=np.float64)


		amplitudeArray = np.array([A1, 0, A2])
		# VAL will be the amplitude values
		VAL = 1
		for i in range(1,len(stepList+2)):
			pulseSeq[stepList[i-1]+(1-VAL):stepList[i]+VAL] = VAL*(amplitudeArray[i-1])
			# The (1-VAL) and +Val are there to ensure that the pulse-on-time
			# is exactly as specified
			VAL+=1; VAL%=2  #Switch VAL from 1 to 0 and vice versa

		# pulseSeq *= A
		return pulseSeq

	@amplitude_profile
	def ThreePulses_varA(self, t, time1, gap1, time2, gap2, time3, A1=1, A2=1, A3=1):
		numPoints1 = int(round(time1/SAMPLESTEP))
		numPointsGap1 = int(round(gap1/SAMPLESTEP))
		numPoints2 = int(round(time2/SAMPLESTEP))
		numPointsGap2 = int(round(gap2/SAMPLESTEP))
		numPoints3 = int(round(time3/SAMPLESTEP))
		# Specify a list of steps and take cumulative sum
		# in order to get the indices where a transition happens
		stepList = [0,numPoints1,numPointsGap1,numPoints2,numPointsGap2,numPoints3]
		stepList = np.cumsum(stepList)
		pulseSeq = np.zeros(len(t), dtype=np.float64)

		#print(stepList)
		amplitudeArray = np.array([A1, 0, A2, 0, A3])
		# VAL will be the amplitude values
		VAL = 1
		for i in range(1,len(stepList+2)):
			pulseSeq[stepList[i-1]+(1-VAL):stepList[i]+VAL] = VAL*(amplitudeArray[i-1])
			#pulseSeq[stepList[i-1]+(1-VAL):stepList[i]+VAL] = (amplitudeArray[i-1])
			# The (1-VAL) and +Val are there to ensure that the pulse-on-time
			# is exactly as specified
			VAL+=1; VAL%=2  #Switch VAL from 1 to 0 and vice versa

		#pulseSeq *= A
		#np.savetxt('pulseseq.Rb87v',pulseSeq,delimiter = ',')
		return pulseSeq

	@amplitude_profile
	def FourPulses(self, t, time1, gap1, time2, gap2, time3, gap3, time4, A=1):
		numPoints1 = int(round(time1/SAMPLESTEP))
		numPointsGap1 = int(round(gap1/SAMPLESTEP))
		numPoints2 = int(round(time2/SAMPLESTEP))
		numPointsGap2 = int(round(gap2/SAMPLESTEP))
		numPoints3 = int(round(time3/SAMPLESTEP))
		numPointsGap3 = int(round(gap3/SAMPLESTEP))
		numPoints4 = int(round(time4/SAMPLESTEP))

		# Specify a list of steps and take cumulative sum
		# in order to get the indices where a transition happens
		stepList = [0,numPoints1,numPointsGap1,numPoints2, numPointsGap2, numPoints3, numPointsGap3, numPoints4]
		stepList = np.cumsum(stepList)
		pulseSeq = np.zeros(len(t), dtype=np.float64)

		# VAL will be the amplitude values
		VAL = 1
		for i in range(1,len(stepList+2)):
			pulseSeq[stepList[i-1]+(1-VAL):stepList[i]+VAL] = VAL
			# The (1-VAL) and +Val are there to ensure that the pulse-on-time
			# is exactly as specified
			VAL+=1; VAL%=2  #Switch VAL from 1 to 0 and vice versa

		pulseSeq *= A
		return pulseSeq

	def EightPulses(self, t, time1, gap1, time2, gap2, time3, gap3, time4, gap4,
							 time5, gap5, time6, gap6, time7, gap7, time8, A=1):
		numPoints1 = int(round(time1/SAMPLESTEP))
		numPointsGap1 = int(round(gap1/SAMPLESTEP))
		numPoints2 = int(round(time2/SAMPLESTEP))
		numPointsGap2 = int(round(gap2/SAMPLESTEP))
		numPoints3 = int(round(time3/SAMPLESTEP))
		numPointsGap3 = int(round(gap3/SAMPLESTEP))
		numPoints4 = int(round(time4/SAMPLESTEP))
		numPointsGap4 = int(round(gap4/SAMPLESTEP))
		numPoints5 = int(round(time5/SAMPLESTEP))
		numPointsGap5 = int(round(gap5/SAMPLESTEP))
		numPoints6 = int(round(time6/SAMPLESTEP))
		numPointsGap6 = int(round(gap6/SAMPLESTEP))
		numPoints7 = int(round(time7/SAMPLESTEP))
		numPointsGap7 = int(round(gap7/SAMPLESTEP))
		numPoints8 = int(round(time8/SAMPLESTEP))


		# Specify a list of steps and take cumulative sum
		# in order to get the indices where a transition happens
		stepList = [0,numPoints1,numPointsGap1,numPoints2, numPointsGap2, numPoints3, numPointsGap3, numPoints4, numPointsGap4,
					  numPoints5,numPointsGap5,numPoints6, numPointsGap6, numPoints7, numPointsGap7, numPoints8]
		stepList = np.cumsum(stepList)
		pulseSeq = np.zeros(len(t), dtype=np.float64)

		# VAL will be the amplitude values
		VAL = 1
		for i in range(1,len(stepList+2)):
			pulseSeq[stepList[i-1]+(1-VAL):stepList[i]+VAL] = VAL
			# The (1-VAL) and +Val are there to ensure that the pulse-on-time
			# is exactly as specified
			VAL+=1; VAL%=2  #Switch VAL from 1 to 0 and vice versa

		pulseSeq *= A
		return pulseSeq

	@amplitude_profile
	def QAOA(self, t, t_gap=0.1, t_calibration=0.0, A=1,
					t1=0, t2=0,t3=0,t4=0,t5=0,t6=0,t7=0,t8=0,t9=0,t10=0,
					val1=1, val2=1, val3=1, val4=1, val5=1, val6=1, val7=1, val8=1, val9=1, val10=1,
					initial_delay=0):
		MAX_NUM_PULSES = 10
		pulse_times = np.array([t1, t2, t3, t4, t5, t6, t7, t8, t9, t10])
		pulse_vals = np.array([val1, val2, val3, val4, val5, val6, val7, val8, val9, val10]) * A

		for i in range(len(pulse_times)):
			if pulse_times[i] > 0:
				pulse_times[i] += t_calibration # Add constant time offset to each pulse time (as long as it is nonzero)

		# Old way of incorporating t_calibration: this adds the calibration to all empty pulses as well as the main pulses, which is not the goal.
		# Fixed by H.Levine, 2021-02-03
		# pulse_times += t_calibration # Add constant time offset to each pulse time


		pulseSeq = np.zeros(len(t), dtype=np.float64)
		currentIndex = int(round(initial_delay / SAMPLESTEP))
		numPtsPerGap = int(round(t_gap / SAMPLESTEP))

		for i in range(MAX_NUM_PULSES):
			numPts = int(round(pulse_times[i] / SAMPLESTEP))
			pulseSeq[currentIndex : currentIndex + numPts] = pulse_vals[i]

			currentIndex += numPts + numPtsPerGap
			if (currentIndex >= len(pulseSeq)):
				break

		return pulseSeq

	@amplitude_profile
	def smoothQAOA(self, t, t_gap=0.1, t_calibration=0.0, A=1,
					t1=0, t2=0,t3=0,t4=0,t5=0,t6=0,t7=0,t8=0,t9=0,t10=0,
					val1=1, val2=1, val3=1, val4=1, val5=1, val6=1, val7=1, val8=1, val9=1, val10=1,
					initial_delay=0, tau=0, enforceEges=1):
		MAX_NUM_PULSES = 10
		pulse_times = np.array([t1, t2, t3, t4, t5, t6, t7, t8, t9, t10])
		pulse_vals = np.array([val1, val2, val3, val4, val5, val6, val7, val8, val9, val10]) * A

		for i in range(len(pulse_times)):
			if pulse_times[i] > 0:
				pulse_times[i] += t_calibration # Add constant time offset to each pulse time (as long as it is nonzero)

		# Old way of incorporating t_calibration: this adds the calibration to all empty pulses as well as the main pulses, which is not the goal.
		# Fixed by H.Levine, 2021-02-03
		# pulse_times += t_calibration # Add constant time offset to each pulse time


		pulseSeq = np.zeros(len(t), dtype=np.float64)
		currentIndex = int(round(initial_delay / SAMPLESTEP))
		initialDelayIndex = currentIndex
		numPtsPerGap = int(round(t_gap / SAMPLESTEP))

		lastRelevantPulse = np.where(pulse_times>0)[0][-1]

		for i in range(MAX_NUM_PULSES):
			numPts = int(round(pulse_times[i] / SAMPLESTEP))
			pulseSeq[currentIndex : currentIndex + numPts] = pulse_vals[i]

			currentIndex += numPts + numPtsPerGap

			if i==0:
				firstPulseIndex = currentIndex
			if i==lastRelevantPulse - 1:
				lastPulseIndex = currentIndex
			if i==lastRelevantPulse:
				lastRelevantIndex = currentIndex

			if (currentIndex >= len(pulseSeq)):
				break

		if tau==0:
			return pulseSeq
		else:
			pulseSeqFourier = np.fft.rfft(pulseSeq)

			totalTime = initial_delay+np.sum(pulse_times)+np.sum(1*(pulse_times>0))*t_gap # initial delay + all pulses + times between pulses

			filterFunction = np.exp(-(tau*np.arange(len(pulseSeqFourier))/(2*totalTime))**2)
			pulseSeqFiltered = np.fft.irfft(filterFunction*pulseSeqFourier)

			if bool(enforceEges):
				startPaddingIndex = initialDelayIndex + np.argmin((pulseSeqFiltered[initialDelayIndex:firstPulseIndex] - pulse_vals[0])**2)
				endPaddingIndex = lastPulseIndex +  np.argmin((pulseSeqFiltered[lastPulseIndex:] - pulse_vals[lastRelevantPulse])**2)
				pulseSeqFiltered[initialDelayIndex:startPaddingIndex] = pulse_vals[0]
				pulseSeqFiltered[endPaddingIndex:lastRelevantIndex] = pulse_vals[lastRelevantPulse]

			return pulseSeqFiltered



##########################
##### PHASE PROFILES #####
##########################

	@phase_profile
	def phaseJump(self, t, time, phi):

		nPoints = int(round(time/SAMPLESTEP))
		phase = np.zeros(len(t))
		phase[nPoints:] = phi   # IN UNITS OF 2*PI
		return phase

	@phase_profile
	def phaseDoubleJump(self, t, time1, phi1, time2, phi2):

		nPoints1 = int(round(time1/SAMPLESTEP))
		nPoints2 = int(round(time2/SAMPLESTEP))

		phase = np.zeros(len(t))

		phase[nPoints1:] = phi1   # IN UNITS OF 2*PI
		phase[nPoints2:] = phi2
		return phase

	def phaseQuadrupleJump(self, t, time1, phi1, time2, phi2, time3, phi3, time4, phi4):

		nPoints1 = int(round(time1/SAMPLESTEP))
		nPoints2 = int(round(time2/SAMPLESTEP))
		nPoints3 = int(round(time3/SAMPLESTEP))
		nPoints4 = int(round(time4/SAMPLESTEP))

		phase = np.zeros(len(t))

		phase[nPoints1:] = phi1   # IN UNITS OF 2*PI
		phase[nPoints2:] = phi2
		phase[nPoints3:] = phi3  # IN UNITS OF 2*PI
		phase[nPoints4:] = phi4
		return phase

	@phase_profile
	def phaseJumpSpline(self, t, time, width, tInf, fMin, fMax, fInf, slope, phi, width2=-1, midT=0.05, fTurnOff=100, holdTime=0):

		if width2 < 0:
			width2 = width

		# Choice of interpolation type
		kinds = {0: "cubic",
				 1: "linear",
				 }

		tLocal = np.copy(t)

		nPoints = int(round(time/SAMPLESTEP))

		# implement the frequency slope
		midF = slope * midT

		#create the five points in time and frequency
		tPoints1 = np.array([0., tInf-midT, tInf, tInf+midT, time])# + tDelay
		fPoints1 = np.array([fMin, fInf-midF, fInf, fInf+midF, fMax])
		fInterp1 = interp1d(tPoints1, fPoints1, kind=kinds[0],
							bounds_error=False, fill_value=(fMin, fMax))

		if fTurnOff > fMax:
			fTurnOff = fMax

		turnOffIndex = np.searchsorted(fInterp1(tLocal[:nPoints]), fTurnOff)

		nPoints_time = int(turnOffIndex)
		nPoints_width = int(round(width/SAMPLESTEP))
		nPoints_width2 = int(round(width2/SAMPLESTEP))
		nPoints_hold = int(round(holdTime/SAMPLESTEP))

		phase = np.zeros(len(t))
		phase[nPoints_width+nPoints_time+nPoints_hold+nPoints_width2:] = phi   # IN UNITS OF 2*PI

		return phase


	@phase_profile
	def phaseModulation(self, t, time, f, A=0.1):

		nPoints = int(round(time/SAMPLESTEP))
		phase = np.zeros(len(t))
		phase[:nPoints] = A*np.sin(2*np.pi*f*t[:nPoints])
		phase[nPoints:] = phase[nPoints-1]
		return phase

	#@phase_profile
	"""
	def QAOA(self, t, t_gap=0.1, t_calibration=0.0,
					t1=0, t2=0,t3=0,t4=0,t5=0,t6=0,t7=0,t8=0,t9=0,t10=0,
					val1=0, val2=0, val3=0, val4=0, val5=0, val6=0, val7=0, val8=0, val9=0, val10=0,
					initial_delay=0):
		MAX_NUM_PULSES = 10
		pulse_times = np.array([t1, t2, t3, t4, t5, t6, t7, t8, t9, t10])
		pulse_vals = np.array([val1, val2, val3, val4, val5, val6, val7, val8, val9, val10])

		pulse_times += t_calibration # Add constant time offset to each pulse time


		pulseSeq = np.zeros(len(t), dtype=np.float64)
		currentIndex = int(round(initial_delay / SAMPLESTEP))
		numPtsPerGap = int(round(t_gap / SAMPLESTEP))

		for i in range(MAX_NUM_PULSES):
			numPts = int(round(pulse_times[i] / SAMPLESTEP))
			pulseSeq[currentIndex : currentIndex + numPts] = pulse_vals[i]

			currentIndex += numPts + numPtsPerGap
			if (currentIndex >= len(pulseSeq)):
				break

		return pulseSeq
	"""


def extract_decorators(cls, decoratorName):
	"""Extract all methods from a class that have a certain decorator"""
	sourcelines = inspect.getsourcelines(cls)[0]
	for i, line in enumerate(sourcelines):
		line = line.strip()
		if line.split('(')[0].strip() == "@"+decoratorName:
			nextLine = sourcelines[i+1]
			name = nextLine.split('def')[1].split('(')[0].strip()
			yield name


FREQUENCY_PROFILES = list(extract_decorators(WaveFormProfile, "frequency_profile"))
AMPLITUDE_PROFILES = list(extract_decorators(WaveFormProfile, "amplitude_profile"))
PHASE_PROFILES = list(extract_decorators(WaveFormProfile, "phase_profile"))


numSegs = 192   # The actual minimum pattern size for any register if two channels are being used
blueAOM_Rb87 = WaveForm(duration=numSegs*SAMPLESTEP, carrier_frequency=CARRIERFREQUENCY_RB87)  # 200MHz AOM
wfp_Rb87 = WaveFormProfile()
blueAOM_Rb87.setAmplitudeProfile(wfp_Rb87.fixedAmplitude, **{'A': 1})
blueAOM_Rb87.generateWaveForm(addResonantDetuning=False)
blueAOMWaveForm_Rb87_fullAmp = blueAOM_Rb87.waveForm[:numSegs]


### NEW ###
blueAOM_Rb87.setAmplitudeProfile(wfp_Rb87.fixedAmplitude, **{'A':AMPLITUDE_SCALING})
blueAOM_Rb87.generateWaveForm(correct_amplitude=True, correct_for_detuning=True,
						 correctLightShift=True, addResonantDetuning=False)
###########

blueAOMWaveForm_Rb87 = blueAOM_Rb87.waveForm[:numSegs]



blueAOM_Rb85 = WaveForm(duration=numSegs*SAMPLESTEP, carrier_frequency=CARRIERFREQUENCY_RB85)  # 200MHz AOM
wfp_Rb85 = WaveFormProfile()
blueAOM_Rb85.setAmplitudeProfile(wfp_Rb85.fixedAmplitude, **{'A': 1})
blueAOM_Rb85.generateWaveForm(addResonantDetuning=False)
blueAOMWaveForm_Rb85_fullAmp = blueAOM_Rb85.waveForm[:numSegs]


### NEW ###
blueAOM_Rb85.setAmplitudeProfile(wfp_Rb85.fixedAmplitude, **{'A':AMPLITUDE_SCALING})
blueAOM_Rb85.generateWaveForm(correct_amplitude=True, correct_for_detuning=True,
						 correctLightShift=True, addResonantDetuning=False)
###########

blueAOMWaveForm_Rb85 = blueAOM_Rb85.waveForm[:numSegs]


if __name__ == '__main__':

	wfp = WaveFormProfile()
	print(FREQUENCY_PROFILES)

	print(list(extract_decorators(WaveFormProfile, "phase_profile")))
	# print(blueAOM.timeGrid)
