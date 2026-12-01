// ELF VMA: 0x192928; Ghidra VMA: 00292928

void FUN_00292928(long param_1,void *param_2)

{
  int iVar1;
  undefined4 uVar2;
  long lVar3;
  
  iVar1 = memcmp(param_2,"MediaProfile",0xd);
  if (iVar1 == 0) {
    lVar3 = *(long *)(param_1 + 0x38);
    if (lVar3 != 0) {
      uVar2 = FUN_002940d4(param_1 + 0x10);
      *(undefined4 *)(lVar3 + 0xea7c) = uVar2;
    }
    *(undefined4 *)(param_1 + 0x28) = 0;
  }
  return;
}

