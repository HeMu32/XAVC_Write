// sidb::InsertUniqueIdBasedOnValue<sidb::ForDateViewValue>
// ELF VMA: 0x295070; Ghidra VMA: 00395070

/* void sidb::InsertUniqueIdBasedOnValue<sidb::ForDateViewValue>(sidb::set*, unsigned int,
   sidb::COL_ID, unsigned int) */

void sidb::InsertUniqueIdBasedOnValue<sidb::ForDateViewValue>
               (set *param_1,undefined4 param_2,int param_3,uint param_4)

{
  byte bVar1;
  char cVar2;
  int iVar3;
  int iVar4;
  uint uVar5;
  uint uVar6;
  uint uVar7;
  undefined8 uVar8;
  undefined8 local_60;
  undefined8 uStack_58;
  undefined8 local_50;
  byte local_35;
  uint local_34;
  undefined8 local_30;
  undefined4 uStack_28;
  uint local_24;
  undefined8 local_20;
  undefined2 local_18;
  undefined2 local_16;
  undefined1 local_14;
  undefined1 local_13;
  undefined1 local_12;
  undefined1 local_11;
  uint local_10;
  uint local_c;
  
  iVar3 = set::size(param_1);
  local_35 = 0;
  local_34 = 0;
  if (iVar3 == 0) {
LAB_003950ac:
    set::push_back(param_1,param_4);
    return;
  }
  iVar4 = GetDriveLetterFromUniqueId(param_4,(char *)&local_35);
  bVar1 = local_35;
  local_10 = param_4;
  if (iVar4 != 0) {
    uVar8 = 0xc;
    local_14 = 3;
    local_16 = 0xe151;
LAB_0039511c:
    local_11 = 0;
    local_12 = 0;
    local_13 = 0;
    local_18 = 0x2470;
    FUN_003896c0(&local_18,uVar8);
    return;
  }
  uVar5 = mpr::msidconv::GetSlotIDFromDriveLetter((msidconv *)PTR_g_msidconv_00402dc8,local_35);
  if (uVar5 == 0xffffffff) {
    uVar8 = 0x10;
    local_14 = 2;
    local_c = (uint)bVar1;
    local_16 = 0xe152;
    goto LAB_0039511c;
  }
  iVar4 = GetValue<sidb::ForDateViewValue>
                    (param_2,param_3,param_4 & 0x1ffff,(ForDateViewValue *)&local_30);
  if (iVar4 != 0) {
    return;
  }
  if (param_3 == 0x5c) {
    local_24 = uVar5;
  }
  if (iVar3 == 1) {
    local_34 = 0;
  }
  else {
    uStack_58 = CONCAT44(local_24,uStack_28);
    local_60 = local_30;
    local_50 = local_20;
    iVar4 = FindPosFromSortedSet<sidb::ForDateViewValue>(param_1,param_3,&local_60,0,0,&local_34);
    if (iVar4 != 0) {
      return;
    }
  }
  uVar6 = set::at(param_1,local_34);
  iVar4 = GetDriveLetterFromUniqueId(uVar6,(char *)&local_35);
  bVar1 = local_35;
  local_10 = uVar6;
  if (iVar4 != 0) {
    uVar8 = 0xc;
    local_14 = 3;
    local_16 = 0xe153;
    goto LAB_0039511c;
  }
  uVar8 = mpr::msidconv::GetSlotIDFromDriveLetter((msidconv *)PTR_g_msidconv_00402dc8,local_35);
  uVar7 = (uint)uVar8;
  if (uVar7 == 0xffffffff) {
    uVar8 = 0x10;
    local_14 = 2;
    local_c = (uint)bVar1;
    local_16 = 0xe154;
    goto LAB_0039511c;
  }
  iVar4 = GetValue<sidb::ForDateViewValue>
                    (uVar8,param_3,uVar6 & 0x1ffff,(ForDateViewValue *)&local_18);
  if (iVar4 != 0) {
    return;
  }
  if (param_3 == 0x5c) {
    local_c = uVar7;
  }
  cVar2 = ForDateViewValue::operator==((ForDateViewValue *)&local_30,(ForDateViewValue *)&local_18);
  if (cVar2 == '\0') {
    cVar2 = ForDateViewValue::operator<((ForDateViewValue *)&local_30,(ForDateViewValue *)&local_18)
    ;
    uVar6 = local_34;
    if (cVar2 != '\0') goto LAB_003952c0;
    if (iVar3 - 1U == local_34) goto LAB_003950ac;
  }
  else {
    uVar6 = local_34;
    if (uVar5 < uVar7) goto LAB_003952c0;
  }
  uVar6 = local_34 + 1;
LAB_003952c0:
  set::insert(param_1,uVar6,param_4);
  return;
}

