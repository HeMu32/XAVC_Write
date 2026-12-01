// FUN_00224594
// Ghidra VMA: 00224594; ELF VMA = Ghidra - 0x100000

undefined8 FUN_00224594(uint param_1,ushort param_2,ushort param_3)

{
  long lVar1;
  short sVar2;
  undefined8 uVar3;
  long lVar4;
  uint uVar5;
  undefined2 local_10;
  undefined2 local_e;
  undefined1 local_c;
  undefined1 local_b;
  undefined1 local_a;
  undefined1 local_9;
  uint local_8;
  
  mpr::thread::normalLock::lock((normalLock *)PTR_DAT_00402858);
  if (param_1 < 4) {
    if ((ushort)(param_2 - 100) < 900) {
      uVar5 = (uint)param_3;
      if ((param_3 - 1 & 0xffff) < 9999) {
        if (PTR_DAT_00402ba8[(ulong)param_1 * 0x5570] == '\0') {
          uVar3 = 2;
          local_c = 3;
          local_b = 0;
          local_10 = 0x2200;
          local_a = 0;
          local_e = 0x804;
          local_9 = 0;
          local_8 = param_1;
          FUN_00222ddc(&local_10,0xc);
        }
        else {
          lVar4 = (ulong)(ushort)(param_2 - 100) * 0x4e6;
          lVar1 = *(long *)(PTR_DAT_00402ba8 + (ulong)param_1 * 0x5570 + 0xb8) + lVar4;
          *(byte *)(lVar1 + (ulong)(param_3 >> 3)) =
               *(byte *)(lVar1 + (ulong)(param_3 >> 3)) & ((byte)(1 << (ulong)(param_3 & 7)) ^ 0xff)
          ;
          if (*(ushort *)(lVar1 + 0x4e2) <= uVar5) {
            FUN_00224474(param_1,1,param_2,uVar5);
          }
          uVar3 = 0;
          lVar4 = *(long *)(PTR_DAT_00402ba8 + (ulong)param_1 * 0x5570 + 0xb8) + lVar4;
          sVar2 = *(short *)(lVar4 + 0x4e4);
          if (sVar2 != 0) {
            *(short *)(lVar4 + 0x4e4) = sVar2 + -1;
          }
        }
        goto LAB_00224600;
      }
      local_e = 0x803;
      local_8 = uVar5;
    }
    else {
      local_e = 0x802;
      local_8 = (uint)param_2;
    }
  }
  else {
    local_e = 0x801;
    local_8 = param_1;
  }
  local_9 = 0;
  local_a = 0;
  local_b = 0;
  local_c = 3;
  local_10 = 0x2200;
  uVar3 = 3;
  FUN_00222ddc(&local_10,0xc);
LAB_00224600:
  mpr::thread::normalLock::unlock((normalLock *)PTR_DAT_00402858);
  return uVar3;
}

