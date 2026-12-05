import struct
import device
import probe
from register import Reg, Reg_f32b, Reg_mapu16, Reg_u16

status_text = {
    1:  'Standby',
    2:  'Alarm',
    6:  'Off (keypad)',
    8:  'Compressor starting',
    9:  'Compressor stopping',
    14: 'Standby',
    15: 'Cooling',
    16: 'Heating',
    17: 'Start failure',
    18: 'Standby',
    22: 'Hot water',
}

class Reg_alarm(Reg_mapu16):
    def __init__(self, base, name):
        super().__init__(base, name, {0: 0, 1: 2}, access='discrete')

class Reg_bitcount(Reg, int):
    def decode(self, values):
        return self.update(sum(values))

# SG Ready contacts A and B, as one mode
class Reg_sgready(Reg, int):
    labels = ['Normal', 'Block', 'Plus', 'Max']

    def __init__(self, base, name, **kwargs):
        super().__init__(base, 2, name, access='coil', text=self.labels,
                         **kwargs)

    def decode(self, values):
        return self.update(values[0] + 2 * values[1])

# The Qube has no identification register: recognise it by plausible
# temperature setpoints at fixed addresses.
class Reg_Qube_ident(Reg, str):
    def __init__(self):
        super().__init__(43, 6, access='input')

    def decode(self, values):
        heat, _, hot_water = struct.unpack('>3f', struct.pack('>6H', *values))
        qube = 10 <= heat <= 70 and 20 <= hot_water <= 70
        return self.update('qube' if qube else None)

class HREnergy_Qube(device.ModbusDevice):
    vendor_id = 'hrenergy'
    vendor_name = 'HR-energy'
    device_type = 'Heat pump'
    productid = 0xFFFF
    productname = 'HR-energy Qube'
    default_role = 'heatpump'
    default_instance = 40
    default_access = 'input'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.alias_regs.update({
            '/SgReady/Mode': ['/SwitchableOutput/0/Dimming'],
        })

    def device_init_late(self):
        super().device_init_late()
        # The Qube reports only its total power
        self.dbus.add_path('/NrOfPhases', 3)

        # SG Ready as a dropdown in the switch pane
        out = '/SwitchableOutput/0'
        self.dbus.add_path(out + '/Name', 'SG Ready')
        self.dbus.add_path(out + '/State', 1)
        self.dbus.add_path(out + '/Status', 0x09)     # on
        self.dbus.add_path(out + '/Settings/Type', 6)
        self.dbus.add_path(out + '/Settings/ValidTypes', 1 << 6)
        self.dbus.add_path(out + '/Settings/Labels', Reg_sgready.labels)

    # no serial number register
    def get_unique(self):
        return 'qube'

    def device_init(self):
        self.data_regs = [
            Reg_f32b(16, '/Compressor/Demand',      1, '%.0f %%'),
            Reg_f32b(18, '/Flow',                   1, '%.1f l/min'),
            Reg_f32b(20, '/Temperature/Supply',     1, '%.1f C'),
            Reg_f32b(22, '/Temperature/Return',     1, '%.1f C'),
            Reg_f32b(24, '/Temperature/SourceIn',   1, '%.1f C'),
            Reg_f32b(26, '/Temperature/SourceOut',  1, '%.1f C'),
            Reg_f32b(30, '/Temperature/HotWater',   1, '%.1f C'),
            Reg_f32b(32, '/Temperature/Outdoor',    1, '%.1f C'),
            Reg_f32b(34, '/Cop',                    1, '%.1f'),
            Reg_u16(38,  '/Status',                 1, status_text),
            Reg_f32b(39, '/Setpoint',               1, '%.1f C'),
            Reg_f32b(45, '/Compressor/Speed',       1, '%.0f rps'),
            Reg_f32b(61, '/Ac/Power',               1, '%.0f W'),
            # split evenly over the phases
            Reg_f32b(61, '/Ac/L1/Power',            3, '%.0f W'),
            Reg_f32b(61, '/Ac/L2/Power',            3, '%.0f W'),
            Reg_f32b(61, '/Ac/L3/Power',            3, '%.0f W'),
            Reg_f32b(69, '/Ac/Energy/Forward',      1, '%.1f kWh'),

            Reg_bitcount(6, 3, '/Heater/Stage', access='discrete'),
            Reg_alarm(15, '/Alarms/Flow'),
            Reg_alarm(18, '/Alarms/Heating'),
            Reg_alarm(20, '/Alarms/Source'),
            Reg_alarm(21, '/Alarms/Global'),
            Reg_alarm(22, '/Alarms/Compressor'),

            Reg_sgready(65, '/SgReady/Mode', write=self.write_sgready),
        ]

    def write_sgready(self, mode):
        if mode not in range(4):
            return False
        rr = self.modbus.write_coils(65, [mode & 1, mode >> 1], unit=self.unit)
        return not rr.isError()

models = {
    'qube': {
        'model': 'Qube',
        'handler': HREnergy_Qube,
    },
}

probe.add_handler(probe.ModelRegister(Reg_Qube_ident(), models,
                                      methods=['tcp'], units=[1]))
