// ELF VMA: 0x191dfc; Ghidra VMA: 00291dfc

undefined8 FUN_00291dfc(long param_1,void *param_2,uint param_3)

{
  uint uVar1;
  uint uVar2;
  undefined8 uVar3;
  
  while( true ) {
    uVar1 = *(uint *)(param_1 + 0x18);
    uVar2 = *(int *)(param_1 + 8) - uVar1;
    if (param_3 < uVar2) {
      memcpy((void *)(*(long *)(param_1 + 0x10) + (ulong)uVar1),param_2,(ulong)param_3);
      *(uint *)(param_1 + 0x18) = *(int *)(param_1 + 0x18) + param_3;
      return 0;
    }
    memcpy((void *)(*(long *)(param_1 + 0x10) + (ulong)uVar1),param_2,(ulong)uVar2);
    *(uint *)(param_1 + 0x18) = *(int *)(param_1 + 0x18) + uVar2;
    uVar3 = FUN_00291d4c(param_1);
    if ((int)uVar3 != 0) break;
    if (uVar2 == param_3) {
      return uVar3;
    }
    param_2 = (void *)((long)param_2 + (ulong)uVar2);
    param_3 = param_3 - uVar2;
  }
  return uVar3;
}

