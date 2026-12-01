// ELF VMA: 0x180e90; Ghidra VMA: 00280e90

undefined8 FUN_00280e90(long param_1,undefined8 param_2,undefined8 param_3,int *param_4)

{
  long lVar1;
  undefined8 uVar2;
  undefined8 uVar3;
  
  lVar1 = *(long *)(param_1 + 8);
  *param_4 = 0;
  if (lVar1 == 0) {
    FUN_001aaa3c(0x2300,0xffffe400,0x28,*(undefined8 *)(param_1 + 0x18));
    uVar2 = 0xb;
  }
  else {
    uVar3 = Fsys_WriteAndFlush();
    if ((int)uVar3 < 0) {
      uVar3 = FUN_00280ae8(uVar3,*(undefined8 *)(param_1 + 0x18),*(undefined8 *)(param_1 + 8),0x14b)
      ;
      return uVar3;
    }
    uVar2 = 0;
    *param_4 = (int)uVar3;
  }
  return uVar2;
}

