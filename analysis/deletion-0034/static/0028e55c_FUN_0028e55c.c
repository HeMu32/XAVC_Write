// FUN_0028e55c
// Ghidra VMA: 0028e55c; ELF VMA = Ghidra - 0x100000

undefined8 FUN_0028e55c(long param_1,short param_2,int *param_3)

{
  short *psVar1;
  int iVar2;
  
  *param_3 = -1;
  if (*(int *)(param_1 + 0xafc60) != 0) {
    iVar2 = 0;
    psVar1 = (short *)(param_1 + 0x34);
    do {
      iVar2 = iVar2 + 1;
      if (*psVar1 == param_2) {
        *param_3 = iVar2;
        return 0;
      }
      psVar1 = psVar1 + 0x22;
    } while (*(int *)(param_1 + 0xafc60) != iVar2);
  }
  return 0x69;
}

