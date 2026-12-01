// sidb::DecrementArrayBinaryRecordRefCount
// Ghidra VMA: 00391718; ELF VMA = Ghidra - 0x100000

/* sidb::DecrementArrayBinaryRecordRefCount(unsigned int, sidb::fileStructure*, unsigned int) */

void sidb::DecrementArrayBinaryRecordRefCount(uint param_1,fileStructure *param_2,uint param_3)

{
  fileStructure *__s;
  uint uVar1;
  ulong uVar2;
  
  __s = param_2 + (ulong)(param_3 * *(int *)(param_2 + 0x30)) + 0x10000;
  if (*(int *)(__s + 8) != 0) {
    *(int *)(__s + 8) = *(int *)(__s + 8) + -1;
  }
  if (*(int *)(__s + 8) == 0) {
    memset(__s,0,(ulong)*(uint *)(param_2 + 0x30));
    *(ulong *)(param_2 + (ulong)(param_3 >> 6) * 8 + 0x4000) =
         *(ulong *)(param_2 + (ulong)(param_3 >> 6) * 8 + 0x4000) &
         (1L << (param_3 & 0x3f) ^ 0xffffffffffffffffU);
    *(int *)(PTR_g_usedRecordNum_00402c18 + (ulong)param_1 * 4) =
         *(int *)(PTR_g_usedRecordNum_00402c18 + (ulong)param_1 * 4) + -1;
    uVar2 = CalcChecksum((uchar *)(param_2 + ((ulong)(param_3 >> 0xd) + 0x10) * 0x400),0x400);
    *(int *)(param_2 + ((ulong)(param_3 >> 0xd) + 0x1f00) * 4) =
         (int)uVar2 + (int)(uVar2 / 0xfffffffb) * 5;
    uVar2 = CalcChecksum((uchar *)(param_2 + 0x7c40),0x3bc);
    *(int *)(param_2 + 0x7ffc) = (int)uVar2 + (int)(uVar2 / 0xfffffffb) * 5;
  }
  uVar1 = *(uint *)(param_2 + 0x34);
  uVar2 = CalcChecksum((uchar *)__s,uVar1);
  *(short *)(__s + uVar1) = (short)uVar2 + (short)(uVar2 / 0xfff1) * 0xf;
  SetFlushArea(param_1,param_3);
  return;
}

