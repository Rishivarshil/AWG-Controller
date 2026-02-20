"""Python wrapper to communicating with M4i-6631-x8 AWG"""

import sys
import ctypes
from time import sleep
import time

import numpy as np

from AWGWaveForms import blueAOMWaveForm_Rb87, SAMPLINGRATE, BYTESPERSAMPLE,blueAOMWaveForm_Rb85

from pyspcm import *

SEGSTEP = 32                        # Minimum step size in one memory segment
datamemoryRb87 = []
for x in range(16):
    datamemoryRb87.append([])
datamemoryRb85 = []
for x in range(16):
    datamemoryRb85.append([])

def aligned_array(alignment, dtype, n_points):
    """Create a pointer to an array of size 'n_points', which is aligned to n
    bytes in RAM (typically 4kb). This prevents errors during upload"""
    mask = alignment - 1
    if alignment == 0 or alignment & mask != 0:
        raise ValueError('alignment is not a power of 2')
    size = n_points *sizeof(dtype) + mask
    buf = (c_char * size)()
    misalignment = addressof(buf) & mask
    if misalignment:
        offset = alignment - misalignment
    else:
        offset = 0
    ptr = (dtype * n_points).from_buffer(buf, offset)
    return ptr

def round_up_to_nearest(x, target=32):
    """Round up a number x to the nearest multiple of 'target' """
    remainder = np.remainder(x, target)
    return x + (target - remainder) * (remainder != 0)


class AWGHardware():
    """Module for setting up and communicating with the AWG card"""

    def __init__(self):
        ### Open card ###

        self.awg_card = spcm_hOpen(create_string_buffer(b'/dev/spcm0'))
        if self.awg_card is None:
            sys.stdout.write("No card found!\n")
            sys.exit()

        self.card_type, self.serial_number, self.fnc_type = self.get_card_info()

        self.card_name = self.card_type_to_name(self.card_type)
        if self.fnc_type == SPCM_TYPE_AO:
            sys.stdout.write("Found: {0} sn {1:05d}\n".format(self.card_name,
                                                              self.serial_number))
        else:
            sys.stdout.write("Card: {0} sn {1:05d} not accessible\n".format(self.card_name,
                                                                            self.serial_number))
            sys.exit()

        ### Set sampling rate and disable clock output ###
        #spcm_dwSetParam_i32(self.awg_card, SPC_CLOCKMODE, SPC_CM_EXTREFCLOCK)
        #spcm_dwSetParam_i32(self.awg_card, SPC_REFERENCECLOCK, MEGA(10))
        spcm_dwSetParam_i64(self.awg_card, SPC_SAMPLERATE, MEGA(SAMPLINGRATE))
        #spcm_dwSetParam_i32(self.awg_card, SPC_CLOCKOUT, 0)


        self.set_external_trigger()
        self.set_digital_out_bits()

        ### Setup the mode ###
        self.setup_sequence_mode()

        ### Set channel output
        amplitude = 2000# in mV
        self.set_channel_amplitude(channel=0, amplitude=amplitude)
        self.set_channel_amplitude(channel=1, amplitude=amplitude)
        # Write initial waveform segments and start the card.
        #self.write_waveform_sequence(2*[blueAOMWaveForm], [1, 1], 2)  
        self.write_waveform_sequence(2*[blueAOMWaveForm_Rb87], [1, 1], atom = 0)
        self.write_waveform_sequence(2*[blueAOMWaveForm_Rb85], [1, 1], atom = 1)
        #self.write_waveform_sequence(2*[blueAOMWaveForm_Rb85], [1, 1], 1)
        #print(2*[blueAOMWaveForm])
        spcm_dwSetParam_i32(self.awg_card, SPC_M2CMD, M2CMD_CARD_START | M2CMD_CARD_ENABLETRIGGER)
        #Kevin added below to enable output trigger
        #spcm_dwSetParam_i32 (self.awg_card, SPC_TRIG_ORMASK, SPC_TMASK_NONE);
        #spcm_dwSetParam_i32 (self.awg_card, SPCM_X0_MODE, SPCM_XMODE_TRIGOUT);
        #spcm_dwSetParam_i32 (self.awg_card, SPCM_XX_ASYNCIO, 0); #set trigger output to LOW
        spcm_dwSetParam_i32 (self.awg_card, SPCM_X0_MODE, SPCM_XMODE_ASYNCOUT);
        spcm_dwSetParam_i32 (self.awg_card, SPCM_XX_ASYNCIO, 0); # set trigger output to LOW
        
        self.force_trigger()


    def get_card_info(self):
        """ Read type, function and S/N and check for D/A card """

        card_type = int32(0)
        spcm_dwGetParam_i32(self.awg_card, SPC_PCITYP, byref(card_type))

        serial_number = int32(0)
        spcm_dwGetParam_i32(self.awg_card, SPC_PCISERIALNO, byref(serial_number))

        fnc_type = int32(0)
        spcm_dwGetParam_i32(self.awg_card, SPC_FNCTYPE, byref(fnc_type))
        return card_type.value, serial_number.value, fnc_type.value

    def card_type_to_name(self, card_type):
        """Extracts name of card from the hardware"""

        s_name = ''
        version = (card_type & TYP_VERSIONMASK)
        if (card_type & TYP_SERIESMASK) == TYP_M2ISERIES:
            s_name = 'M2i.%04x'%version
        elif (card_type & TYP_SERIESMASK) == TYP_M2IEXPSERIES:
            s_name = 'M2i.%04x-Exp'%version
        elif (card_type & TYP_SERIESMASK) == TYP_M3ISERIES:
            s_name = 'M3i.%04x'%version
        elif (card_type & TYP_SERIESMASK) == TYP_M3IEXPSERIES:
            s_name = 'M3i.%04x-Exp'%version
        elif (card_type & TYP_SERIESMASK) == TYP_M4IEXPSERIES:
            s_name = 'M4i.%04x-x8'%version
        elif (card_type & TYP_SERIESMASK) == TYP_M4XEXPSERIES:
            s_name = 'M4x.%04x-x4'%version
        else:
            s_name = 'unknown type'
        return s_name



    def set_external_trigger(self):
        """Define input trigger settings"""
        spcm_dwSetParam_i32(self.awg_card, SPC_TRIG_EXT0_MODE, SPC_TM_POS)
        spcm_dwSetParam_i32(self.awg_card, SPC_TRIG_TERM, 0)
        spcm_dwSetParam_i32(self.awg_card, SPC_TRIG_ORMASK, SPC_TMASK_EXT0)
        spcm_dwSetParam_i32(self.awg_card, SPC_TRIG_EXT0_LEVEL0, 3000)
        #spcm_dwSetParam_i32(self.awg_card, SPC_TRIG_EXT0_LEVEL1, 800)
        #spcm_dwSetParam_i32(self.awg_card, SPC_TRIG_EXT0_ACDC, 1) #Kevin changed this here
        spcm_dwSetParam_i32(self.awg_card, SPC_TRIG_DELAY, 0)
        #spcm_dwSetParam_i32 (self.awg_card, SPCM_X0_MODE, SPCM_XMODE_TRIGOUT)


    def set_digital_out_bits(self):
        """We need a digital channel, which has to be sourced from one of the
        two analog channels.

        As channel 1 is not being used yet, we source the digital outputs from
        bit 15 and 14 of that channel. The other 14 bits (13 through 0) are
        used for analog signals"""

        #dw_xmode = (SPCM_XMODE_DIGOUT | SPCM_XMODE_DIGOUTSRC_CH1 | SPCM_XMODE_DIGOUTSRC_BIT15)
        #spcm_dwSetParam_i32(self.awg_card, SPCM_X0_MODE, dw_xmode)

        #dw_xmode = (SPCM_XMODE_DIGOUT | SPCM_XMODE_DIGOUTSRC_CH1 | SPCM_XMODE_DIGOUTSRC_BIT14)
        #spcm_dwSetParam_i32(self.awg_card, SPCM_X1_MODE, dw_xmode)

    def setup_sequence_mode(self):
        """Setup sequence mode, where card memory gets divided into memory
        segments that are played in a user-defined sequence."""
        #spcm_dwSetParam_i32 (self.awg_card, SPCM_X0_MODE, SPCM_XMODE_ASYNCOUT) #Kevin added this
        spcm_dwSetParam_i32(self.awg_card, SPC_CARDMODE, SPC_REP_STD_SEQUENCE)
        spcm_dwSetParam_i32(self.awg_card, SPC_SEQMODE_MAXSEGMENTS, 16)
        spcm_dwSetParam_i32(self.awg_card, SPC_SEQMODE_STARTSTEP, 1)

        # Enable both channels to reduce minimum memory segment size and to
        # make use of digital output, which is sourced from CH1
        spcm_dwSetParam_i64(self.awg_card, SPC_CHENABLE, CHANNEL0|CHANNEL1)


        spcm_dwSetParam_i32(self.awg_card, SPC_CLOCKMODE, SPC_CM_INTPLL)
        spcm_dwSetParam_i64(self.awg_card, SPC_ENABLEOUT0, 1)
        spcm_dwSetParam_i64(self.awg_card, SPC_ENABLEOUT1, 1)

        self.set_channels = int32(0)
        spcm_dwGetParam_i32(self.awg_card, SPC_CHCOUNT, byref(self.set_channels))

    def set_channel_amplitude(self, channel, amplitude):
        """Set the channel value and its amplitude"""

        channel_amp = {0: SPC_AMP0, 1: SPC_AMP1}
        spcm_dwSetParam_i32(self.awg_card, channel_amp[channel], int32(amplitude))


    def write_memory_segment(self, segment_number, data, atom, trig=False,
                             mw_pulse=False,
                             mw_delay_samples=0,
                             mw_duration_samples=0):
        """
        Write a waveform to a single AWG memory segment.

        Parameters :
        ------------
        segment_number : int
            Number of target segment (Counting from 1 upwards)
        data : array-like
            Full waveform time trace, sample by sample
        trig : bool
            Whether or not the AWG should output a trigger pulse on output X0
        mw_pulse : bool
            Whether or not the AWG should output a ionisation microwave TTL
            pulse on output X1
        mw_duration_samples : int
            Number of samples during a microwave ionisation pulse
		0 is Rb87
		1 is Rb85
		2 is both
        """
        print("ATOM FLAG", atom)
        data_length = len(data)
        if atom == 0:
            other_length = len(datamemoryRb85[segment_number])
        if atom == 1:
            other_length = len(datamemoryRb87[segment_number])
        if atom == 2:
            other_length = data_length

        total_length = max(data_length,other_length)
        waveform_length = int(round_up_to_nearest(total_length, target=32))

        buffer_size = waveform_length * BYTESPERSAMPLE * self.set_channels.value

        qwBufferSize = uint64(buffer_size)
        pvBuffer = aligned_array(4096, c_char, qwBufferSize.value)
        new_data = np.zeros(2*waveform_length, dtype=np.int16)
        if atom ==  0 and any(datamemoryRb85[segment_number]) == 1:
           # print(1)
            datamemoryRb87[segment_number] = np.zeros(len(data),dtype = np.int16)
            datamemoryRb87[segment_number] = data
           # print("segment_number is", segment_number)
            if len(data) == len(datamemoryRb85[segment_number]):
            #    print("1A")
                new_data[:2*len(data):2] = data
                new_data[1:(2*len(datamemoryRb85[segment_number])+1):2] = datamemoryRb85[segment_number]
            if len(data) >len(datamemoryRb85[segment_number]):
            #    print("1B")
                new_data[:2*len(data):2] = data
                new_data[1:(2*len(datamemoryRb85[segment_number])+1):2] = datamemoryRb85[segment_number]
                new_data[(2*len(datamemoryRb85[segment_number])+1):2*len(data):2] = 0
            if len(data) < len(datamemoryRb85[segment_number]):
             #   print("1C")
                new_data[:2*len(data):2] = data
                new_data[2*len(data):2*len(datamemoryRb85[segment_number]):2] = 0
                new_data[1:(2*len(datamemoryRb85[segment_number])+1):2] = datamemoryRb85[segment_number]

        if atom ==  0 and any(datamemoryRb85[segment_number]) == 0:
            #print(2)
            datamemoryRb87[segment_number] = data
            new_data = np.zeros(2*waveform_length, dtype=np.int16)
            new_data[:2*len(data):2] = data

        if atom ==  1 and any(datamemoryRb87[segment_number]) == 1:
          #  print(3)
            datamemoryRb85[segment_number] = data
            if len(data) == len(datamemoryRb87[segment_number]):
             #   print("3A")
                new_data[1:2*len(data)+1:2] = data
                new_data[:(2*len(datamemoryRb87[segment_number])):2] = datamemoryRb87[segment_number]
            if len(data) >len(datamemoryRb87[segment_number]):
             #   print("3B")
                new_data[1:2*len(data)+1:2] = data
                new_data[:(2*len(datamemoryRb87[segment_number])):2] = datamemoryRb87[segment_number]
                new_data[(2*len(datamemoryRb87[segment_number])):2*len(data):2] = 0
            if len(data) < len(datamemoryRb87[segment_number]):
              #  print("3C")
                new_data[1:2*len(data)+1:2] = data
                new_data[2*len(data)+1:2*len(datamemoryRb87[segment_number])+1:2] = 0
                new_data[:(2*len(datamemoryRb87[segment_number])):2] = datamemoryRb87[segment_number]
              #  print("segment_number is", segment_number)

        if atom ==  1 and any(datamemoryRb87[segment_number]) == 0:
          #  print(4)
            datamemoryRb85[segment_number] = data
            new_data = np.zeros(2*waveform_length, dtype=np.int16)
            new_data[1:2*len(data)+1:2] = data
        #print(atom)
        #new_data = np.zeros(2*waveform_length, dtype=np.int16)

        # if atom == 0:
        #     new_data[:2*len(data):2] = data
        # if atom == 1:
        #     new_data[1:(2*len(data)+1):2] = data
        if atom == 2:
            new_data[:2*len(data):2] = data
            new_data[1:(2*len(data)+1):2] = data
        #print(new_data[:100])
        #np.savetxt('Rb87.Rb87v',new_data[:2*len(data):2],delimiter = ',')
        #np.savetxt('Rb85.Rb87v',new_data[1:(2*len(data)+1):2],delimiter = ',')
        raw_data = new_data.ctypes.data_as(ctypes.POINTER(ctypes.c_int16))
        ctypes.memmove(pvBuffer, raw_data, qwBufferSize.value)

        ### Set up data memory and transfer data
        spcm_dwSetParam_i32(self.awg_card, SPC_SEQMODE_WRITESEGMENT, segment_number)
        spcm_dwSetParam_i32(self.awg_card, SPC_SEQMODE_SEGMENTSIZE, waveform_length)
        



        dw_error = spcm_dwDefTransfer_i64(self.awg_card, SPCM_BUF_DATA,
                                          SPCM_DIR_PCTOCARD, int32(0),
                                          pvBuffer, uint64(0),
                                          int32(buffer_size))
        spcm_dwSetParam_i32(self.awg_card, SPC_M2CMD, M2CMD_DATA_STARTDMA | M2CMD_DATA_WAITDMA)

        return dw_error


    def setup_sequence(self, data_segments, loops):
        """Set up memory segment sequence"""

        for i in range(len(data_segments)):
            print('i: ', i)
            step = i
            segment = i
            loop = loops[i]
            if i == len(data_segments)-1:
                next_seg = 0
                condition = SPCSEQ_ENDLOOPONTRIG
            else:
                next_seg = i+1
                condition = SPCSEQ_ENDLOOPALWAYS #KEVIN EDIT HERE
                #condition = SPCSEQ_ENDLOOPONTRIG #KEVIN EDIT HERE
            Value = int64((condition << 32) | (loop << 32) | (next_seg << 16) | segment)
            err = spcm_dwSetParam_i64(self.awg_card, SPC_SEQMODE_STEPMEM0 + step, Value)


        # Start in the last step, with a looped segment
        dw_error = spcm_dwSetParam_i32(self.awg_card, SPC_SEQMODE_STARTSTEP, len(data_segments)-1)
        return dw_error


    def force_trigger(self):
        """Send a software trigger"""
        status = int32()
        spcm_dwGetParam_i32(self.awg_card, SPC_M2STATUS, byref(status))


        ret_val = spcm_dwSetParam_i32(self.awg_card, SPC_M2CMD, M2CMD_CARD_FORCETRIGGER)

        #spcm_dwSetParam_i32 (stCard.hDrv, SPCM_X0_MODE, SPCM_XMODE_ASYNCOUT);
        #spcm_dwSetParam_i32 (stCard.hDrv, SPCM_XX_ASYNCIO, 0); # set trigger output to LOW


        # spcm_dwSetParam_i32 (self.awg_card, SPCM_X0_MODE, SPCM_XMODE_ASYNCOUT)
        # spcm_dwSetParam_i32 (self.awg_card, SPCM_X1_MODE, SPCM_XMODE_ASYNCOUT)
        # spcm_dwSetParam_i32 (self.awg_card, SPCM_X2_MODE, SPCM_XMODE_ASYNCOUT)
        # spcm_dwSetParam_i32 (self.awg_card, SPCM_XX_ASYNCIO, 0) # programming a high pulse on output
        # spcm_dwSetParam_i32 (self.awg_card, SPCM_XX_ASYNCIO, 2)
        # spcm_dwSetParam_i32 (self.awg_card, SPCM_XX_ASYNCIO, 0)
        spcm_dwSetParam_i32 (self.awg_card, SPCM_XX_ASYNCIO, 0) # programming a high pulse on output
        spcm_dwSetParam_i32 (self.awg_card, SPCM_XX_ASYNCIO, 1)
        spcm_dwSetParam_i32 (self.awg_card, SPCM_XX_ASYNCIO, 0)
        print("Force Trigger Event")
        print("Force trigger: ret = ", ret_val)
    


        # sys.stdout.flush()

    def start_card(self, force_trigger = True):
        spcm_dwSetParam_i32(self.awg_card, SPC_M2CMD,
                            M2CMD_CARD_START | M2CMD_CARD_ENABLETRIGGER)

        if force_trigger:
            self.force_trigger()
            print("Where it was actually force triggered")

    def stop_card(self):
        spcm_dwSetParam_i32(self.awg_card, SPC_M2CMD, M2CMD_CARD_STOP)


    def write_waveform_sequence(self, data_segments, loops, atom, trig_segment=1,
                                restart_card=False):
        """Create buffer and fill with data"""

        if restart_card:
            spcm_dwSetParam_i32(self.awg_card, SPC_M2CMD, M2CMD_CARD_STOP)
            


        for i, seg in enumerate(data_segments):
            # Set trig=True only on first segment - leads to digital out trigger signal
            self.write_memory_segment(i, seg, trig=(i == trig_segment),atom = atom)
            

        ### Set up sequence memory
        self.setup_sequence(data_segments=data_segments, loops=loops)

        if restart_card:
            spcm_dwSetParam_i32(self.awg_card, SPC_M2CMD,
                                M2CMD_CARD_START | M2CMD_CARD_ENABLETRIGGER)

        ### Force trigger, otherwise you have to run the hardware trigger once
        self.force_trigger()
        print("newly written forced trigger")


    def shutdown(self):
        """Shut down card"""
        spcm_vClose(self.awg_card)


if __name__ == '__main__':

    #data_segments = [np.zeros(192, dtype=np.int16),
                     # np.zeros(1920, dtype=np.int16),
                     # np.zeros(1920, dtype=np.int16),
                     # blueAOMWaveForm,
                     # np.zeros(1920, dtype=np.int16),
                     # blueAOMWaveForm]
    data_segments = [blueAOMWaveForm_Rb87]
    print("Does it get here?")
    AWG = AWGHardware()
    print(blueAOMWaveForm_Rb87[:100])
    print("Does it get here2?")
    AWG.write_memory_segment(1, blueAOMWaveForm_Rb87, trig=False,atom = 2)
    AWG.write_memory_segment(2, blueAOMWaveForm_Rb87, trig=False,atom = 2)
    AWG.write_memory_segment(3, blueAOMWaveForm_Rb87, trig=False,atom = 2)
    AWG.setup_sequence(data_segments, loops)


    #AWG.shutdown()
