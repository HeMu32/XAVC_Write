// ELF VMA: 0x192f30; Ghidra VMA: 00292f30

void FUN_00292f30(long param_1,void *param_2,undefined8 param_3)

{
  int iVar1;
  undefined4 uVar2;
  long lVar3;
  
  iVar1 = memcmp(param_2,"Properties",0xb);
  if (iVar1 == 0) {
    if (*(char *)(param_1 + 0x49) == '\0') {
      *(undefined1 *)(param_1 + 0x49) = 1;
      FUN_00292f28(param_1,param_3);
      uVar2 = 2;
      goto LAB_00292f84;
    }
    uVar2 = 0x13;
  }
  else {
    iVar1 = memcmp(param_2,"Contents",9);
    if (iVar1 != 0) {
      return;
    }
    if (*(char *)(param_1 + 0x4a) == '\0') {
      *(undefined1 *)(param_1 + 0x4a) = 1;
      FUN_00292f2c(param_1,param_3);
      lVar3 = *(long *)(param_1 + 0x38);
      uVar2 = FUN_002940d4(param_1 + 0x10);
      *(undefined4 *)(lVar3 + 0x20) = uVar2;
      uVar2 = 4;
      goto LAB_00292f84;
    }
    uVar2 = 0x14;
  }
  *(undefined4 *)(param_1 + 0x2c) = uVar2;
  uVar2 = 6;
LAB_00292f84:
  *(undefined4 *)(param_1 + 0x28) = uVar2;
  return;
}

