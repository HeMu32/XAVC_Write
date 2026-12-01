// ELF VMA: 0x192008; Ghidra VMA: 00292008

undefined8 FUN_00292008(long param_1,undefined1 param_2,uint param_3)

{
  int iVar1;
  undefined8 uVar2;
  ulong uVar3;
  
  uVar3 = 0;
  while( true ) {
    if (uVar3 == param_3) {
      return 0;
    }
    *(undefined1 *)(*(long *)(param_1 + 0x10) + (ulong)*(uint *)(param_1 + 0x18)) = param_2;
    iVar1 = *(int *)(param_1 + 0x18) + 1;
    *(int *)(param_1 + 0x18) = iVar1;
    if ((iVar1 == *(int *)(param_1 + 8)) && (uVar2 = FUN_00291d4c(param_1), (int)uVar2 != 0)) break;
    uVar3 = uVar3 + 1;
  }
  return uVar2;
}

