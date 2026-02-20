"""Oscilloscope connection module for pulse calibration purposes"""


import sys
import struct
import socket
from time import sleep

import numpy as np


class RigolScope():
    """Module to communicate with a Rigol oscilloscope"""
    def __init__(self, ip):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.socket.connect((ip, 5555))

        self.setup_data_acquisition()

    def close(self):
        """Close network connection"""
        self.socket.close()

    def send(self, string, block=True):
        """Send an SCPI command"""
        send_string = string + "\n"
        self.socket.send(send_string.encode())

        if block:
            self.block_until_ready()

    def receive(self):
        """Receive data from oscilloscope"""
        buffer_size = 1024
        data = bytearray()

        while True:
            newdata = self.socket.recv(buffer_size)

            data += newdata

            if len(newdata) < buffer_size:
                break

            sleep(0.005)

        return data

    def ask(self, string):
        """Send a query"""
        self.send(string, block=False)
        return self.receive()

    def get_name(self):
        """Get identification string from device"""
        return self.ask("*IDN?")

    def block_until_ready(self):
        """Block access until ready"""
        for _ in range(10):
            self.send("*OPC?", block=False)
            opc_response = self.receive()
            if opc_response[0] == '1':
                break
            sleep(0.001)

    def setup_data_acquisition(self):
        """Set up acquisition"""
        print()
        print("Setting up data acquisition...")
        sys.stdout.flush()

        self.send(":WAV:MODE RAW")

        self.send(":WAV:FORM BYTE")

        self.send(":WAV:START 1")
        self.send(":WAV:STOP 1000")

        print("Done setting up data acquisition.")
        print()

        print("Determining settings for each channel...")
        sys.stdout.flush()
        self.xinc = float(self.ask(":WAV:XINC?"))

        self.yincs = []
        self.yrefs = []
        self.yors = []

        for i in range(4):
            self.send(":WAV:SOUR CHAN{:d}".format(i+1))
            self.yincs.append(float(self.ask(":WAV:YINC?")))
            self.yrefs.append(float(self.ask(":WAV:YREF?")))
            self.yors.append(float(self.ask(":WAV:YOR?")))
        print("Done determining settings:")
        print()
        sys.stdout.flush()


    def get_channel_data(self, channel, force_channel_setting=False):
        """Read out a scope channel"""

        if force_channel_setting:
            self.send(":WAV:SOUR CHAN{:d}".format(channel))
        self.xinc = float(self.ask(":WAV:XINC?"))
        print("Channel is: ", channel)
        data_string = self.ask(":WAV:DATA?")[12:-5] #Remove preamble bytes
        data_binary = np.array(struct.unpack("B"*len(data_string), data_string))

        data = (data_binary - self.yors[channel-1] - self.yrefs[channel-1]) * self.yincs[channel-1]
        times = self.xinc * np.arange(len(data))
        return times, data

    def set_channel_scale(self, channel, volt):
        """Set vertical scale"""
        self.send(":CHAN{}:SCAL {}".format(str(channel), str(volt)))

    def set_channel_offset(self, channel, volt):
        """Set vertical offset"""
        self.send(":CHAN{}:OFFS {}".format(str(channel), str(volt)))

    def set_time_scale(self, sec):
        """Set horizontal time scale"""
        self.send(":TIM:MAIN:SCAL {}".format(str(sec)))

    def set_time_offset(self, sec):
        """Set horizontal time delay"""
        self.send(":TIM:MAIN:OFFS {}".format(str(sec)))

def get_pulse(dev, scope, channel):
    """Get a single channel output"""
    dev.force_trigger()
    return scope.get_channel_data(channel)[1]

def get_average_pulse(number, dev, scope, channel):
    """For some reason the first trace is filled with zeros, so drop it"""
    times = scope.get_channel_data(channel)[0]
    data = np.zeros((len(times), number + 1))
    for i in range(number + 1):
        data[i] = get_pulse(dev, scope, channel)
    return times, np.mean(data[1:], axis=0)


def test_scope():
    """Quick test run to get a pulse from the scope"""
    scope = RigolScope("10.135.71.77")
    #scope = RigolScope("10.135.71.249")
    print(scope.get_name())
    print(scope.get_channel_data(1)[1])#setChannelScale(2, 0.05)
    scope.set_time_scale(0.5e-6)
    scope.set_time_offset(5e-6)

# def main():
#     """Quick test run to get a pulse from the scope"""
#     #scope = RigolScope("10.135.71.249")
#     print(scope.get_name())
#     #scope.set_time_scale(0.5e-6)
#     #scope.set_time_offset(5e-6)
#     print(scope.get_channel_data(0)[1])#setChannelScale(2, 0.05)
#
# if __name__ == "__main__":
#     main()
