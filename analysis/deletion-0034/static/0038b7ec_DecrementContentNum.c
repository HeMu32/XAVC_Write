// sidb::DecrementContentNum
// Ghidra VMA: 0038b7ec; ELF VMA = Ghidra - 0x100000

/* sidb::DecrementContentNum(unsigned int, sidb::ContentTypeInternal) */

void sidb::DecrementContentNum(ulong param_1,uint param_2)

{
  long lVar1;
  
  lVar1 = *(long *)(PTR_gp_db_004017c8 + (param_1 & 0xffffffff) * 8);
  *(int *)(lVar1 + 0x7c80) = *(int *)(lVar1 + 0x7c80) + -1;
  if (param_2 == 1) {
    *(int *)(lVar1 + 0x7c84) = *(int *)(lVar1 + 0x7c84) + -1;
    return;
  }
  if (param_2 != 0) {
    if (3 < param_2) {
      return;
    }
    *(int *)(lVar1 + 0x7c88) = *(int *)(lVar1 + 0x7c88) + -1;
  }
  return;
}

