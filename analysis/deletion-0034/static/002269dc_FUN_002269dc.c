// FUN_002269dc
// Ghidra VMA: 002269dc; ELF VMA = Ghidra - 0x100000

undefined8 FUN_002269dc(uint param_1,ushort param_2)

{
  long lVar1;
  undefined *puVar2;
  undefined *this;
  long lVar3;
  undefined8 uVar4;
  
  this = PTR_DAT_00402b18;
  puVar2 = PTR_DAT_00402908;
  if (param_1 < 4) {
    uVar4 = 3;
    if ((param_2 - 1 & 0xffff) < 9999) {
      lVar3 = (ulong)param_1 * 0x16a8;
      uVar4 = 2;
      if (PTR_DAT_00402908[lVar3] != '\0') {
        mpr::thread::normalLock::lock((normalLock *)PTR_DAT_00402b18);
        lVar1 = (ulong)(param_2 >> 3) + lVar3;
        puVar2[lVar1 + 3] = puVar2[lVar1 + 3] & ((byte)(1 << (ulong)(param_2 & 7)) ^ 0xff);
        *(int *)(puVar2 + lVar3 + 0x167c) = *(int *)(puVar2 + lVar3 + 0x167c) + -1;
        mpr::thread::normalLock::unlock((normalLock *)this);
        uVar4 = 0;
      }
    }
    return uVar4;
  }
  return 3;
}

