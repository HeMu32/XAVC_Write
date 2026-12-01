// ELF VMA: 0x183adc; Ghidra VMA: 00283adc

undefined8 FUN_00283adc(long *param_1)

{
  int iVar1;
  undefined8 uVar2;
  code *pcVar3;
  LocalTime aLStack_28 [16];
  undefined8 local_18;
  undefined8 uStack_10;
  undefined8 local_8;
  
  iVar1 = mpr::time::GetLTM(aLStack_28);
  if (iVar1 == 0) {
    local_18 = 0;
    uStack_10 = 0;
    local_8 = 0;
    if (*(char *)((long)param_1 + 0xafc75) == '\0') {
      pcVar3 = *(code **)(*param_1 + 0x350);
    }
    else {
      pcVar3 = *(code **)(*param_1 + 0x348);
    }
    uVar2 = (*pcVar3)(param_1,aLStack_28,&local_18);
    if ((int)uVar2 == 0) {
      uVar2 = (**(code **)(*(long *)param_1[1] + 0x58))((long *)param_1[1],&local_18);
    }
  }
  else {
    uVar2 = 0;
  }
  return uVar2;
}

