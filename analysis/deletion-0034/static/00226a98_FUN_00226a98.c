// FUN_00226a98
// Ghidra VMA: 00226a98; ELF VMA = Ghidra - 0x100000

undefined8 FUN_00226a98(uint param_1,char param_2,ushort param_3)

{
  int iVar1;
  long lVar2;
  undefined *puVar3;
  undefined *this;
  undefined8 uVar4;
  long lVar5;
  
  this = PTR_DAT_00402b18;
  puVar3 = PTR_DAT_00402908;
  uVar4 = 3;
  if (param_1 < 4) {
    uVar4 = 3;
    if ((param_3 - 1 & 0xffff) < 999) {
      lVar5 = (ulong)param_1 * 0x16a8;
      uVar4 = 2;
      if (PTR_DAT_00402908[lVar5] != '\0') {
        mpr::thread::normalLock::lock((normalLock *)PTR_DAT_00402b18);
        lVar2 = (ulong)(param_3 >> 3) + lVar5 + (long)(char)(param_2 + -0x41) * 0x7d;
        iVar1 = *(int *)(puVar3 + lVar5 + 0x1680);
        puVar3[lVar2 + 0x4e5] = puVar3[lVar2 + 0x4e5] & ((byte)(1 << (ulong)(param_3 & 7)) ^ 0xff);
        *(int *)(puVar3 + lVar5 + 0x1680) = iVar1 + -1;
        lVar5 = (char)(param_2 + -0x41) + lVar5;
        puVar3[lVar5 + 0x119a] = puVar3[lVar5 + 0x119a] + -1;
        mpr::thread::normalLock::unlock((normalLock *)this);
        uVar4 = 0;
      }
    }
  }
  return uVar4;
}

