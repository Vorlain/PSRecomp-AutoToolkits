import os, sys, struct, subprocess
from run_ge_test import (build_project, make_elf, i_type, r_type, lui, addiu, bne, lw, sw, jal, li,
                         FIN, EXIT, VBLANK, DATA, A0, A1, V0, T0, T1, T2, T3, SP, RA, JR_RA, NOP)

# A synthetic game that runs one case per instruction or branch form. Each case leaves its result in v0;
# the first wrong one ends the game with its number (from 1) as the exit code, and PASS means all were right.
PASS, T8, T9 = 0x600D, 24, 25

def bits(x): return struct.unpack('<I', struct.pack('<f', x))[0]
def spec3(rs, rt, rd, fn, sa): return (0x1F << 26) | r_type(rs, rt, rd, fn, sa)
def j(target): return (0x02 << 26) | ((target >> 2) & 0x03FFFFFF)
def cop1(fmt, ft, fs, fd=0, fn=0): return (0x11 << 26) | (fmt << 21) | (ft << 16) | (fs << 11) | (fd << 6) | fn
def mtc1(rt, fs): return cop1(0x04, rt, fs)
def mfc1(rt, fs): return cop1(0x00, rt, fs)
def f_args(a, b=0): return li(T0, a) + [mtc1(T0, 1)] + li(T1, b) + [mtc1(T1, 2)]                 # f1 = a, f2 = b, as bits

def alu(fn, a, b): return li(T0, a) + li(T1, b) + [r_type(T0, T1, V0, fn)]                          # v0 = a op b
def madd(fn, a, b, get): return li(T0, 5) + [r_type(T0, 0, 0, 0x11)] + li(T0, 0x20) + [r_type(T0, 0, 0, 0x13)] + muldiv(fn, a, b, get)   # hi 5, lo 0x20
def muldiv(fn, a, b, get): return li(T0, a) + li(T1, b) + [r_type(T0, T1, 0, fn), r_type(0, 0, V0, get)]
def fpu(fn, a, b=0, fmt=0x10): return f_args(a, b) + [cop1(fmt, 2, 1, 3, fn), mfc1(V0, 3)]          # v0 = bits of f1 op f2
def cvt_w(x, mode): return li(T2, mode) + [cop1(0x06, T2, 31)] + fpu(0x24, bits(x)) + [cop1(0x06, 0, 31)]
# v0 = 1 (the delay slot) + 0x10 (the code a taken branch skips) + 0x100 (its target)
def branch(setup, word): return setup + [addiu(V0, 0, 0), word, addiu(V0, V0, 1), addiu(V0, V0, 0x10), addiu(V0, V0, 0x100)]

MFHI, MFLO, HI_BIT = 0x10, 0x12, 0x80000000
NEG = lambda v: -v & 0xFFFFFFFF
# The store keeps g++ from working the division out itself, where it would not trap.
div_overflow = li(T0, HI_BIT) + li(T1, NEG(1)) + li(T2, DATA) + [sw(T1, 0, T2), r_type(T0, T1, 0, 0x1A)]
def llsc(between): return li(T1, DATA) + [addiu(T0, 0, 6), sw(T0, 4, T1), i_type(0x30, T1, T0, 0), *between, *li(T1, DATA), addiu(V0, 0, 7), i_type(0x38, T1, V0, 4)]
CASES = [
    ('mult lo', muldiv(0x18, NEG(3), 5, MFLO), NEG(15)), ('mult hi', muldiv(0x18, NEG(3), 5, MFHI), NEG(1)),
    ('multu lo', muldiv(0x19, NEG(3), 7, MFLO), NEG(21)), ('multu hi', muldiv(0x19, NEG(3), 7, MFHI), 6),
    ('div lo', muldiv(0x1A, NEG(7), 2, MFLO), NEG(3)), ('div hi', muldiv(0x1A, NEG(7), 2, MFHI), NEG(1)),
    ('divu lo', muldiv(0x1B, NEG(7), 2, MFLO), 0x7FFFFFFC), ('divu hi', muldiv(0x1B, NEG(7), 2, MFHI), 1),
    ('div overflow lo', div_overflow + [r_type(0, 0, V0, MFLO)], HI_BIT), ('div overflow hi', div_overflow + [r_type(0, 0, V0, MFHI)], 0),
    # By zero: what a PSP leaves there (as the two overflows above, from pspautotests' cpu_div).
    ('div by 0 lo', muldiv(0x1A, 100, 0, MFLO), NEG(1)), ('div 0 by 0 lo', muldiv(0x1A, 0, 0, MFLO), NEG(1)), ('div below 0 by 0 lo', muldiv(0x1A, NEG(100), 0, MFLO), 1), ('div by 0 hi', muldiv(0x1A, NEG(100), 0, MFHI), NEG(100)),
    ('divu by 0 lo', muldiv(0x1B, 100, 0, MFLO), 0xFFFF), ('divu large by 0 lo', muldiv(0x1B, 0x12345678, 0, MFLO), NEG(1)), ('divu by 0 hi', muldiv(0x1B, 100, 0, MFHI), 100),
    ('divu FFFF by 0 lo', muldiv(0x1B, 0xFFFF, 0, MFLO), 0xFFFF), ('divu 10000 by 0 lo', muldiv(0x1B, 0x10000, 0, MFLO), NEG(1)),
    ('madd lo', madd(0x1C, NEG(3), 7, MFLO), 0x0B), ('madd hi', madd(0x1C, NEG(3), 7, MFHI), 5), ('madd borrow', madd(0x1C, NEG(33), 1, MFHI), 4),
    ('maddu lo', madd(0x1D, NEG(3), 7, MFLO), 0x0B), ('maddu hi', madd(0x1D, NEG(3), 7, MFHI), 12),    # 5:20 + 6:FFFFFFEB
    ('msub lo', madd(0x2E, NEG(3), 7, MFLO), 0x35), ('msub hi', madd(0x2E, NEG(3), 7, MFHI), 5), ('msub borrow', madd(0x2E, 33, 1, MFHI), 4),
    ('msubu lo', madd(0x2F, NEG(3), 7, MFLO), 0x35), ('msubu hi', madd(0x2F, NEG(3), 7, MFHI), NEG(2)),
    ('mthi', li(T0, 77) + [r_type(T0, 0, 0, 0x11), r_type(0, 0, V0, MFHI)], 77),
    ('mtlo', li(T0, 78) + [r_type(T0, 0, 0, 0x13), r_type(0, 0, V0, MFLO)], 78),
    ('sllv', alu(0x04, 36, 0x80000001), 0x10), ('srlv', alu(0x06, 36, 0x80000001), 0x08000000),    # 36 & 31 = 4
    ('srav', alu(0x07, 36, 0x80000001), 0xF8000000),
    ('rotr', li(T0, 0x11223344) + [r_type(1, T0, V0, 0x02, 8)], 0x44112233),
    ('rotrv', li(T0, 36) + li(T1, 0x80000001) + [r_type(T0, T1, V0, 0x06, 1)], 0x18000000),
    ('max', alu(0x2C, NEG(1), 1), 1), ('min', alu(0x2D, NEG(1), 1), NEG(1)),
    ('sltiu', li(T0, 5) + [i_type(0x0B, T0, V0, -1)], 1), ('slti', li(T0, 5) + [i_type(0x0A, T0, V0, -1)], 0),
    ('ins', li(V0, 0x11223344) + li(T0, 0xAB) + [spec3(T0, V0, 15, 0x04, 8)], 0x1122AB44),
    ('seh', li(T0, 0x18000) + [spec3(0, T0, V0, 0x20, 0x18)], 0xFFFF8000),
    ('wsbh', li(T0, 0x11223344) + [spec3(0, T0, V0, 0x20, 0x02)], 0x22114433),
    ('wsbw', li(T0, 0x11223344) + [spec3(0, T0, V0, 0x20, 0x03)], 0x44332211),
    ('bitrev', li(T0, 0x8312A4F6) + [spec3(0, T0, V0, 0x20, 0x14)], 0x6F2548C1),
    ('clz', alu(0x16, 0x12345, 0), 15), ('clz 0', alu(0x16, 0, 0), 32), ('clo', alu(0x17, 0xFFFE0000, 0), 15), ('clo -1', alu(0x17, NEG(1), 0), 32),
    ('add.s', fpu(0x00, bits(2.25), bits(1.5)), bits(3.75)), ('sub.s', fpu(0x01, bits(2.25), bits(1.5)), bits(0.75)),
    ('mul.s', fpu(0x02, bits(2.25), bits(1.5)), bits(3.375)), ('div.s', fpu(0x03, bits(6.75), bits(1.5)), bits(4.5)),
    ('sqrt.s', fpu(0x04, bits(6.25)), bits(2.5)), ('abs.s', fpu(0x05, bits(-2.25)), bits(2.25)),
    ('mov.s', fpu(0x06, bits(5.5)), bits(5.5)), ('neg.s', fpu(0x07, bits(2.25)), bits(-2.25)),
    ('cvt.s.w', fpu(0x20, NEG(3), fmt=0x14), bits(-3.0)),
    ('cvt.w.s nearest', cvt_w(3.5, 0), 4), ('cvt.w.s nearest even', cvt_w(2.5, 0), 2), ('cvt.w.s to zero', cvt_w(-3.5, 1), NEG(3)),
    ('cvt.w.s to zero, above 0', cvt_w(3.5, 1), 3),
    ('cvt.w.s up', cvt_w(3.25, 2), 4), ('cvt.w.s down', cvt_w(-3.25, 3), NEG(4)),
    ('round.w.s, mode to zero', li(T2, 1) + [cop1(0x06, T2, 31)] + fpu(0x0C, bits(3.5)) + [cop1(0x06, 0, 31)], 4),
    ('cfc1 version', li(V0, 9) + [cop1(0x02, V0, 0)], 0x3351), ('cfc1 unused', li(T0, 3) + [cop1(0x06, T0, 31), cop1(0x02, V0, 25), cop1(0x06, 0, 31)], 0),
    ('ctc1 read-only', li(T0, 3) + [cop1(0x06, T0, 0), cop1(0x02, V0, 31)], 0), ('ctc1 unused bits', li(T0, NEG(1)) + [cop1(0x06, T0, 31), cop1(0x02, V0, 31), cop1(0x06, 0, 31)], 0x181FFFF),
    ('cfc1', li(T0, 3) + [cop1(0x06, T0, 31), cop1(0x10, 0, 0, 0, 0x32), cop1(0x02, V0, 31), cop1(0x06, 0, 31)], 0x800003),   # with the flag of c.eq
    ('ctc1 clears the flag', branch([cop1(0x10, 0, 0, 0, 0x32), cop1(0x06, 0, 31)], cop1(0x08, 1, 0, 0, 2)), 0x111),
    ('ctc1 sets the flag', branch(li(T0, 0x800000) + [cop1(0x06, T0, 31)], cop1(0x08, 1, 0, 0, 2)) + [cop1(0x06, 0, 31)], 0x101),
    ('lwc1, swc1', li(T1, DATA + 8) + li(T0, 0x12345678) + [sw(T0, -8, T1), i_type(0x31, T1, 4, -8), i_type(0x39, T1, 4, 4), lw(V0, 4, T1)], 0x12345678),
    # sc stores and gives 1 only after an ll, with no system call between.
    ('sc before any ll', li(T1, DATA) + [addiu(V0, 0, 7), i_type(0x38, T1, V0, 4)], 0),
    ('ll', li(T1, DATA + 16) + li(T0, 0x1234) + [sw(T0, -4, T1), i_type(0x30, T1, V0, -4)], 0x1234),
    ('ll, sc', llsc([NOP]), 1), ('ll, sc stores', llsc([NOP]) + [lw(V0, 4, T1)], 7),
    ('ll, sc, sc', llsc([i_type(0x38, T1, T2, 4)]), 1),
    ('ll, syscall, sc', llsc([0x0C]), 0), ('ll, syscall, sc stores nothing', llsc([0x0C]) + [lw(V0, 4, T1)], 6),
    ('ll, system function, sc', llsc([jal(VBLANK), NOP]), 0),
    ('break', li(V0, 5) + [0x0D], 5),                                                                   # a warning, looked for below
    ('jalr', li(T9, FIN) + [addiu(A1, 0, 2), r_type(T9, 0, RA, 0x09), addiu(T9, 0, 0)], 9),   # the delay slot clears the target
    # A jal's link, moved on to what the jalr's is: the second NOP is the jalr's delay slot, and frame returns through ra after it.
    ('jalr link', li(T9, FIN) + [jal(FIN), NOP, addiu(RA, RA, 12), r_type(T9, 0, T0, 0x09), NOP, r_type(T0, RA, V0, 0x23)], 0),
]
CASES += [(name + ' sets ra before its delay slot', li(T9, FIN) + [word, r_type(RA, 0, T0, 0x21), r_type(RA, T0, V0, 0x23)], 0)
          for name, word in (('jal', jal(FIN)), ('jalr', r_type(T9, 0, RA, 0x09)))]
for name, fn, wants in (('c.eq.s', 0x32, (0, 1, 0)), ('c.lt.s', 0x3C, (1, 0, 0)), ('c.le.s', 0x3E, (1, 1, 0))):
    for a, want in zip((1.0, 2.0, 3.0), wants):                                                      # a against 2.0
        for tf in (0, 1):                                                                            # bc1f, bc1t
            CASES.append((f'{name} {a} 2.0, bc1{"ft"[tf]}', branch(f_args(bits(a), bits(2.0)) + [cop1(0x10, 2, 1, 0, fn)], cop1(0x08, tf, 0, 0, 2)),
                          0x101 if want == tf else 0x111))
# The word at DATA is 44332211 and v0 is 0F0E0D0C (loads) or 12345678 (stores). The results are pspautotests' (lsu), from a PSP.
for name, op, wants in (('lwl', 0x22, (0x110E0D0C, 0x22110D0C, 0x3322110C, 0x44332211)), ('lwr', 0x26, (0x44332211, 0x0F443322, 0x0F0E4433, 0x0F0E0D44)),
                        ('swl', 0x2A, (0x44332212, 0x44331234, 0x44123456, 0x12345678)), ('swr', 0x2E, (0x12345678, 0x34567811, 0x56782211, 0x78332211))):
    for off, want in enumerate(wants):
        CASES.append((f'{name} {off}', li(T1, DATA + 8) + li(T0, 0x44332211) + [sw(T0, -8, T1)] + li(V0, 0x0F0E0D0C if op < 0x28 else 0x12345678)
                      + [i_type(op, T1, V0, off - 8)] + ([] if op < 0x28 else [lw(V0, -8, T1)]), want))
INF, NAN = 0x7F800000, 0x7FC00000
for name, fn, wants in (('round.w.s', 0x0C, (2, 4, -4)), ('trunc.w.s', 0x0D, (2, 3, -3)), ('ceil.w.s', 0x0E, (3, 4, -3)), ('floor.w.s', 0x0F, (2, 3, -4))):
    CASES += [(f'{name} {x}', fpu(fn, bits(x)), want & 0xFFFFFFFF) for x, want in zip((2.5, 3.5, -3.5), wants)]
for name, fn in ('round.w.s', 0x0C), ('trunc.w.s', 0x0D), ('ceil.w.s', 0x0E), ('floor.w.s', 0x0F), ('cvt.w.s', 0x24):
    CASES += [(f'{name} {x}', fpu(fn, b), want) for x, b, want in (('inf', INF, 0x7FFFFFFF), ('-inf', INF | HI_BIT, HI_BIT), ('nan', NAN, 0x7FFFFFFF), ('2^31', bits(2.0 ** 31), 0x7FFFFFFF), ('3e9', bits(3e9), 0x7FFFFFFF))]
# Every c.cond.s of 1.0, 2.0, 3.0 and a NaN against 2.0, each after a c.eq.s that sets the flag: v0 gets a bit for each, the first one highest.
for n, (name, want) in enumerate((('f', 0b0000), ('un', 0b0001), ('eq', 0b0100), ('ueq', 0b0101), ('olt', 0b1000), ('ult', 0b1001), ('ole', 0b1100), ('ule', 0b1101),
                                  ('sf', 0b0000), ('ngle', 0b0001), ('seq', 0b0100), ('ngl', 0b0101), ('lt', 0b1000), ('nge', 0b1001), ('le', 0b1100), ('ngt', 0b1101))):
    CASES.append((f'c.{name}.s', [addiu(V0, 0, 0)] + sum((f_args(a, bits(2.0)) + [cop1(0x10, 2, 2, 0, 0x32), cop1(0x10, 2, 1, 0, 0x30 + n), cop1(0x02, T0, 31), r_type(0, T0, T0, 0x02, 23),
                  r_type(V0, V0, V0, 0x21), r_type(V0, T0, V0, 0x21)] for a in (bits(1.0), bits(2.0), bits(3.0), NAN)), []), want))
f1_is_0 = [mtc1(T0, 1), mtc1(0, 2), cop1(0x10, 2, 1, 0, 0x32)]
for name, word, yes, no, setup in (
        ('bltz', i_type(0x01, T0, 0, 2), NEG(1), 0, []), ('bgez', i_type(0x01, T0, 1, 2), 0, NEG(1), []),
        ('beql', i_type(0x14, T0, T1, 2), 5, 1, li(T1, 5)), ('bnel', i_type(0x15, T0, T1, 2), 1, 5, li(T1, 5)),
        ('blezl', i_type(0x16, T0, 0, 2), 0, 1, []), ('bgtzl', i_type(0x17, T0, 0, 2), 1, 0, []),
        ('bltzl', i_type(0x01, T0, 2, 2), NEG(1), 0, []), ('bgezl', i_type(0x01, T0, 3, 2), 0, NEG(1), []),
        ('bc1fl', cop1(0x08, 2, 0, 0, 2), bits(1.0), 0, f1_is_0), ('bc1tl', cop1(0x08, 3, 0, 0, 2), 0, bits(1.0), f1_is_0)):
    CASES.append((name + ' taken', branch(li(T0, yes) + setup, word), 0x101))
    CASES.append((name + ' not taken', branch(li(T0, no) + setup, word), 0x110 if name[-1] == 'l' else 0x111))

# The other side of 0, which an == or != in place of the < or > would get wrong.
CASES += [('blezl below 0', branch(li(T0, NEG(1)), i_type(0x16, T0, 0, 2)), 0x101), ('bgtzl below 0', branch(li(T0, NEG(1)), i_type(0x17, T0, 0, 2)), 0x110),
          ('bltz above 0', branch(li(T0, 1), i_type(0x01, T0, 0, 2)), 0x111), ('bgez above 0', branch(li(T0, 1), i_type(0x01, T0, 1, 2)), 0x101)]

# Functions the cases call, at FIN. To the generator a jal's target starts one, and so does an addiu sp, sp, -N outside the others.
FUNCS, at = [], {}
def func(name, words): at[name] = FIN + len(FUNCS) * 4; FUNCS.extend(words)
func('frame', [addiu(SP, SP, -16), addiu(V0, A1, 7), JR_RA, addiu(SP, SP, 16)])                       # v0 = a1 + 7
func('early', [bne(A1, 0, 3), NOP, JR_RA, addiu(V0, 0, 11), JR_RA, addiu(V0, 0, 22)])                # 11 if a1 is 0, else 22
# The same with data between: a call to far below the code, and an ins whose last bit is below its first.
func('early data', [bne(A1, 0, 5), NOP, JR_RA, addiu(V0, 0, 11), jal(0x08500000), spec3(0, 0, 0, 0x04, 5), JR_RA, addiu(V0, 0, 22)])
func('jr', li(T0, at['frame']) + [r_type(T0, 0, 0, 0x08), addiu(T0, 0, 0)])                          # the delay slot clears the target
func('branch out', [i_type(0x04, 0, 0, -(len(FUNCS) + 1)), addiu(A1, 0, 9)])                         # beq to frame
func('after a branch', [addiu(SP, SP, -16), addiu(V0, 0, 90), JR_RA, addiu(SP, SP, 16)])             # only a pointer leads here
func('late sp', [addiu(V0, 0, 5), addiu(SP, SP, -16), addiu(V0, V0, 6), JR_RA, addiu(SP, SP, 16)])
func('sp in a delay slot', [i_type(0x04, A1, 0, 2), addiu(SP, SP, -16), addiu(V0, 0, 7), JR_RA, addiu(SP, SP, 16)])
func('branch over the frame', [i_type(0x04, A1, 0, 4), addiu(V0, 0, 5), addiu(SP, SP, -16), addiu(V0, 0, 7), addiu(SP, SP, 16), JR_RA, addiu(V0, V0, 0x100)])
func('loop over the frame', [addiu(A1, A1, -1), addiu(SP, SP, -16), addiu(V0, V0, 1), bne(A1, 0, -4), addiu(SP, SP, 16), JR_RA, NOP])
func('call before a function', [jal(at['frame']), addiu(A1, 0, 5)])                                  # to the generator, a call that ends a function never returns
func('loop past a return', [addiu(A1, A1, -1), bne(A1, 0, 3), addiu(V0, V0, 1), JR_RA, NOP, i_type(0x04, 0, 0, -6), NOP])
func('loop through a frame behind a return', [bne(A1, 0, 3), NOP, JR_RA, NOP, addiu(SP, SP, -16), addiu(A1, A1, -1), addiu(V0, V0, 1), i_type(0x04, 0, 0, -8), addiu(SP, SP, 16)])
func('run on', [addiu(V0, 0, 30)])                                                                    # into the next one, which a case calls too
func('run on to', [addiu(V0, V0, 3), JR_RA, NOP])
# Each of these ends without a return, and only a pointer leads to the function behind it. Where frame does return, a PSP
# would run on after the call; the generated function returns.
func('call at the end', [jal(at['frame']), addiu(A1, 0, 3)])
func('after a call', [addiu(SP, SP, -16), addiu(V0, 0, 91), JR_RA, addiu(SP, SP, 16)])
func('jump at the end', [j(at['frame']), addiu(A1, 0, 4)])
func('after a jump', [addiu(SP, SP, -16), addiu(V0, 0, 92), JR_RA, addiu(SP, SP, 16)])
func('jumped to', [addiu(V0, 0, 93), JR_RA, NOP])                                                     # only the next one leads here
func('tail jump', [j(at['jumped to']), NOP])
# Jumps forward over one function to another: from no stack frame to one, and the other way round.
func('jump over', [j(FIN + (len(FUNCS) + 5) * 4), NOP])
func('jumped over', [addiu(V0, 0, 94), JR_RA, NOP])
func('target', [addiu(SP, SP, -16), addiu(V0, 0, 95), JR_RA, addiu(SP, SP, 16)])
func('jump over, no frame', [j(FIN + (len(FUNCS) + 7) * 4), NOP, NOP])                                # the second NOP aligns the next one
func('jumped over, no frame', [addiu(SP, SP, -16), addiu(V0, 0, 96), JR_RA, addiu(SP, SP, 16)])
func('target, no frame', [addiu(V0, 0, 97), JR_RA, NOP])
for name, word in ('bgez zero', i_type(0x01, 0, 1, -(len(FUNCS) + 1))), ('beql zero', i_type(0x14, 0, 0, -(len(FUNCS) + 7))), \
                  ('bgezal zero', i_type(0x01, 0, 0x11, -(len(FUNCS) + 13))), ('bgezall zero', i_type(0x01, 0, 0x13, -(len(FUNCS) + 19))):   # always taken, to frame
    func(name, [word, addiu(A1, 0, 6)])
    func('after ' + name, [addiu(SP, SP, -16), addiu(V0, 0, 98), JR_RA, addiu(SP, SP, 16)])
# A branch that calls, on the ra that a1 gives: v0 = 1 (the delay slot) + 0x100 (its target) + 0x10 + how far
# ra is off after it. It may not call, so the stack frame behind it belongs to the same function.
func('link target', [addiu(V0, V0, 0x100), JR_RA, NOP])                                               # only these lead here
LINKS = ('bltzal', 0x10), ('bgezal', 0x11), ('bltzall', 0x12), ('bgezall', 0x13)
for name, rt in LINKS:
    here = FIN + len(FUNCS) * 4
    func(name, [r_type(RA, 0, T3, 0x21), r_type(A1, 0, RA, 0x21), i_type(0x01, RA, rt, (at['link target'] - here) // 4 - 3), addiu(V0, V0, 1), addiu(SP, SP, -16), addiu(V0, V0, 0x10)]
         + li(T0, here + 16) + [r_type(RA, T0, T0, 0x23), r_type(V0, T0, V0, 0x21), r_type(T3, 0, RA, 0x21), JR_RA, addiu(SP, SP, 16)])
# Such a branch to the next instruction reads the address: v0 = 1 (the delay slot) + 0x10 + how far ra is off.
for name, rt in ('bgezal next', 0x11), ('bgezall next', 0x13):
    here = FIN + len(FUNCS) * 4
    func(name, [r_type(RA, 0, T3, 0x21), i_type(0x01, 0, rt, 1), addiu(V0, V0, 1), addiu(SP, SP, -16), addiu(V0, V0, 0x10)]
         + li(T0, here + 12) + [r_type(RA, T0, T0, 0x23), r_type(V0, T0, V0, 0x21), r_type(T3, 0, RA, 0x21), JR_RA, addiu(SP, SP, 16)])
here = FIN + len(FUNCS) * 4                                                                           # a jal does too; a1 = 0 goes past it
func('jal next', [r_type(RA, 0, T3, 0x21), i_type(0x04, A1, 0, 4), NOP, jal(here + 20), addiu(V0, V0, 1), addiu(V0, V0, 0x10), addiu(V0, V0, 2), r_type(T3, 0, RA, 0x21), JR_RA, NOP])
func('bgezal next function', [r_type(RA, 0, T3, 0x21), i_type(0x01, 0, 0x11, 1), addiu(V0, V0, 1)])  # a case calls the next one too
func('next function', [addiu(V0, V0, 0x10), r_type(T3, 0, RA, 0x21), JR_RA, NOP])
# Functions that jump or call into the middle of another, as hand-written code does.
def beq0(rs, target, extra=0): return i_type(0x04, rs, 0, (target - (FIN + (len(FUNCS) + extra) * 4)) // 4 - 1)   # from the word `extra` of the next function
func('shared', [addiu(V0, V0, 1), addiu(V0, V0, 2), addiu(V0, V0, 4), JR_RA, NOP])
func('into the middle', [beq0(0, at['shared'] + 8), addiu(V0, V0, 0x10)])
# A loop: the first runs on into the second, which jumps to the third, which goes back to the middle of the first.
func('loop start', [addiu(V0, V0, 2), addiu(A1, A1, -1), addiu(V0, V0, 1)])
func('loop part', [j(FIN + (len(FUNCS) + 2) * 4), NOP])
func('loop end', [bne(A1, 0, -5), NOP, JR_RA, NOP])
func('into its own middle', [r_type(RA, 0, T3, 0x21), i_type(0x01, 0, 0x11, 2), addiu(V0, V0, 1), r_type(T3, 0, RA, 0x21), addiu(V0, V0, 0x10), JR_RA, addiu(RA, 0, 0)])
# A loop whose first function ends with a call, which to the generator never returns.
func('call at the end of a part', [bne(A1, 0, 4), NOP, jal(at['frame']), addiu(A1, 0, 5)])
func('part behind a call', [addiu(V0, 0, 1), addiu(V0, V0, 0x20), addiu(A1, A1, -1), bne(A1, 0, -8), NOP, JR_RA, NOP])
# The first ends with a call into its own middle if a1 is below 0, and runs on into the second.
func('call and run on', [r_type(RA, 0, T3, 0x21), beq0(0, FIN + (len(FUNCS) + 6) * 4, 1), NOP, addiu(V0, V0, 2), JR_RA, NOP, i_type(0x01, A1, 0x10, -4), addiu(V0, V0, 1)])
func('behind call and run on', [addiu(V0, V0, 0x20), r_type(T3, 0, RA, 0x21), JR_RA, NOP])
# The same, with the first instruction of the second as the delay slot of that call.
func('call before its slot', [r_type(RA, 0, T3, 0x21), beq0(0, FIN + (len(FUNCS) + 6) * 4, 1), NOP, addiu(V0, V0, 2), JR_RA, NOP, i_type(0x01, A1, 0x10, -4)])
func('slot of that call', [addiu(V0, V0, 1), addiu(V0, V0, 0x20), r_type(T3, 0, RA, 0x21), JR_RA, NOP])
# The first ends with a call into the second if a1 is below 0, and runs on into the second, which the call returns to.
# The second also has a call to where that call goes, which it never makes.
func('call and run on there', [r_type(RA, 0, T3, 0x21), i_type(0x01, A1, 0x10, 4), addiu(V0, V0, 1)])
func('there', [i_type(0x01, 0, 0x10, 2), addiu(V0, V0, 0x20), r_type(T3, 0, RA, 0x21), addiu(V0, V0, 2), JR_RA, NOP])
# again calls itself through again by jump, with a1 = 0. Behind that call is an end that same end jumps to.
func('again', [i_type(0x04, A1, 0, 8), NOP, r_type(RA, 0, T3, 0x21), jal(FIN + (len(FUNCS) + 11) * 4), addiu(A1, 0, 0), addiu(V0, V0, 1), r_type(T3, 0, RA, 0x21), JR_RA, NOP, JR_RA, NOP])
func('again by jump', [beq0(0, at['again'], 0), NOP])
func('same end', [r_type(RA, 0, T3, 0x21), beq0(0, at['again'] + 20, 1), NOP])
# whole calls part, which by a1 returns to it (0), returns for it by jumping to its end (below 0), or goes on to a function
# outside: tail (2), or the one t9 points to (1). tail back leads to part again, by pointer and with a1 - 1.
func('tail', [addiu(V0, V0, 0x200), JR_RA, NOP])
func('whole', [r_type(RA, 0, T3, 0x21), jal(FIN + (len(FUNCS) + 7) * 4), addiu(V0, V0, 1), addiu(V0, V0, 0x10), r_type(T3, 0, RA, 0x21), JR_RA, NOP])
func('part', [i_type(0x01, A1, 0, -4), addiu(V0, V0, 0x100), beq0(A1, FIN + (len(FUNCS) + 9) * 4, 2), addiu(T0, A1, -2),
              beq0(T0, at['tail'], 4), NOP, r_type(T9, 0, 0, 0x08), addiu(T9, 0, 0), NOP, JR_RA, NOP])
func('tail back', li(T0, at['part']) + [r_type(T0, 0, 0, 0x08), addiu(A1, A1, -1)])
func('tail back to the end', li(T0, at['part']) + [r_type(T0, 0, 0, 0x08), addiu(A1, 0, -1)])
def run(name, *a1): return [addiu(V0, 0, 0), *(a1 or [NOP]), jal(at[name]), NOP]
def run_ptr(name): return [addiu(V0, 0, 0)] + li(T9, at[name]) + [r_type(T9, 0, RA, 0x09), NOP]
CASES += [('return before a branch target', run('early', addiu(A1, 0, 0)), 11), ('branch past a return', run('early', addiu(A1, 0, 1)), 22),
          ('return before data', run('early data', addiu(A1, 0, 0)), 11), ('branch past a return and data', run('early data', addiu(A1, 0, 1)), 22),
          ('jr to a function', run('jr', addiu(A1, 0, 2)), 9), ('branch to another function', run('branch out'), 16),
          ('sp lowered after the first instruction', run('late sp'), 11),
          ('sp lowered in a delay slot', run('sp in a delay slot', addiu(A1, 0, 1)), 7), ('branch taken there', run('sp in a delay slot', addiu(A1, 0, 0)), 0),
          ('frame', run('branch over the frame', addiu(A1, 0, 1)), 0x107), ('branch over the frame', run('branch over the frame', addiu(A1, 0, 0)), 0x105),
          ('loop over the frame', run('loop over the frame', lui(A1, 0x40)), 0x400000),               # deep recursion if it were calls
          ('loop past a return', run('loop past a return', lui(A1, 0x40)), 0x400000),
          ('loop through a frame behind a return', run('loop through a frame behind a return', lui(A1, 0x40)), 0x400000),
          ('run on into the next function', run('run on'), 33), ('the next function', run('run on to'), 3),
          ('function after a branch', run_ptr('after a branch'), 90), ('call before a function', run('call before a function'), 12),
          ('call at the end', run('call at the end'), 10), ('function after a call', run_ptr('after a call'), 91),
          ('jump at the end', run('jump at the end'), 11), ('function after a jump', run_ptr('after a jump'), 92),
          ('jump to a function nothing calls', run('tail jump'), 93)]
CASES += [(name, run(name), want) for name, want in (('jump over', 95), ('jump over, no frame', 97), ('bgez zero', 13), ('beql zero', 13), ('bgezal zero', 13), ('bgezall zero', 13),
                                            ('bgezal next', 0x11), ('bgezall next', 0x11), ('bgezal next function', 0x11))]
CASES += [('jal next', run('jal next', addiu(A1, 0, 1)), 0x13), ('branch past a jal next', run('jal next', addiu(A1, 0, 0)), 2),
          ('next function', [addiu(V0, 0, 0), jal(at['next function']), r_type(RA, 0, T3, 0x21)], 0x10)]
CASES += [(name + ' by pointer', run_ptr(name), want) for name, want in (
    ('target', 95), ('jumped over, no frame', 96), ('after bgez zero', 98), ('after beql zero', 98), ('after bgezal zero', 98), ('after bgezall zero', 98))]

CASES += [(f'{name} {a1}', run(name, addiu(A1, 0, a1)), 0x111 if (a1 < 0) == (rt in (0x10, 0x12)) else 0x10 + (rt < 0x12)) for name, rt in LINKS for a1 in (-1, 1)]

CASES += [(name, run(name, addiu(A1, 0, a1)), want) for name, a1, want in (
    ('shared', 0, 7), ('into the middle', 0, 0x14), ('loop part', 0, 0), ('loop end', 0, 0), ('into its own middle', 0, 0x21),
    ('call at the end of a part', 1, 0x20), ('call at the end of a part', 2, 0x40), ('call at the end of a part', 0, 12), ('part behind a call', 1, 0x21),
    ('call and run on', -1, 0x23), ('call and run on', 0, 0x21), ('call before its slot', -1, 0x23), ('call before its slot', 0, 0x21),
    ('call and run on there', -1, 0x25), ('call and run on there', 0, 0x23),
    ('again', 1, 1), ('again', 0, 0), ('same end', 0, 1), ('part', 0, 0x100), ('tail back', 1, 0x100))]
CASES += [('loop through another function', run('loop start', lui(A1, 0x40)), 0x400002)]              # deep recursion if it were calls
CASES += [(f'whole: {name}', li(T9, at[to]) + run('whole', addiu(A1, 0, a1)), want) for name, a1, to, want in (
    ('part returns', 0, 'tail', 0x111), ('part returns for it', -1, 'tail', 0x101), ('part goes on outside', 2, 'tail', 0x311),
    ('part goes on by pointer', 1, 'tail', 0x311), ('part comes back by pointer', 1, 'tail back', 0x211),
    ('part comes back and returns for it', 1, 'tail back to the end', 0x201))]
CASES += [(name, [addiu(V0, 0, 0), jal(at[name]), r_type(RA, 0, T3, 0x21)], want) for name, want in (('behind call and run on', 0x20), ('slot of that call', 0x21), ('there', 0x22), ('tail back to the end', 0x100))]

def game_code():
    checks = [words + li(T8, want) for _, words, want in CASES]
    total, code = sum(len(c) + 2 for c in checks) + 2, []          # + 2: the li of PASS
    for n, c in enumerate(checks, 1):
        code += c
        code += [bne(V0, T8, total - len(code) - 1), addiu(A0, 0, n)]
    return code + li(A0, PASS) + [jal(EXIT), NOP, JR_RA, NOP], FUNCS

if __name__ == '__main__':
    out = os.path.join(os.path.dirname(__file__), '..', 'build', 'insn_test')
    os.makedirs(out, exist_ok=True)
    elf = os.path.join(out, 'insn_test.elf')
    make_elf(elf, *game_code())
    exe = build_project(elf, out)
    assert os.path.getsize(os.path.join(out, 'recompiled_game.cpp')) < 1 << 20, 'Data that reads as a call made the code grow'
    res = subprocess.run([exe, '--headless'], cwd=out, timeout=60, capture_output=True, text=True)
    got = res.returncode & 0xFFFFFFFF
    assert got == PASS, f'Wrong result: {CASES[got - 1][0]}' if 1 <= got <= len(CASES) else f'Exit code 0x{got:08X}'
    assert 'break at 0x' in res.stdout, 'No warning at the break'
    assert 'Unresolved' not in res.stdout, res.stdout
    print(f'[PASS] {len(CASES)} instruction and branch cases')
