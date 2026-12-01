// sidb::FindPosFromSortedSet<sidb::ForDateViewValue>
// ELF VMA: 0x2949fc; Ghidra VMA: 003949fc

/* int sidb::FindPosFromSortedSet<sidb::ForDateViewValue>(sidb::set*, sidb::COL_ID,
   sidb::ForDateViewValue, bool, bool, unsigned int*) */

int sidb::FindPosFromSortedSet<sidb::ForDateViewValue>
              (set *param_1,int param_2,ForDateViewValue *param_3,char param_4,char param_5,
              uint *param_6)

{
  undefined *puVar1;
  undefined *puVar2;
  char cVar3;
  int iVar4;
  uint uVar5;
  int iVar6;
  uint uVar7;
  uint uVar8;
  uint uVar9;
  uint uVar10;
  uint uVar11;
  uint uVar12;
  uint uVar13;
  undefined2 *puVar14;
  headerStructure *this;
  headerStructure *this_00;
  headerStructure *this_01;
  undefined8 uVar15;
  uint local_78;
  byte local_59;
  undefined2 local_58;
  undefined2 local_56;
  undefined1 local_54;
  undefined1 local_53;
  undefined1 local_52;
  undefined1 local_51;
  undefined4 local_50;
  uint local_4c;
  ForDateViewValue local_48 [12];
  uint local_3c;
  undefined8 local_38;
  ForDateViewValue local_30 [12];
  uint local_24;
  undefined8 local_20;
  undefined2 local_18;
  undefined2 uStack_16;
  undefined1 uStack_14;
  undefined1 uStack_13;
  undefined1 uStack_12;
  undefined1 uStack_11;
  undefined4 local_10;
  uint local_c;
  undefined8 local_8;
  
  iVar4 = set::size(param_1);
  local_59 = 0;
  uVar5 = set::at(param_1,0);
  iVar6 = GetDriveLetterFromUniqueId(uVar5,(char *)&local_59);
  puVar2 = PTR_g_msidconv_00402dc8;
  if (iVar6 == 0) {
    uVar5 = mpr::msidconv::GetSlotIDFromDriveLetter((msidconv *)PTR_g_msidconv_00402dc8,local_59);
    puVar1 = PTR_gp_db_004017c8;
    if (uVar5 == 0xffffffff) {
      uStack_16 = 0x1a2;
      uVar7 = 0;
    }
    else {
      uVar13 = iVar4 - 1;
      this = *(headerStructure **)(PTR_gp_db_004017c8 + (ulong)uVar5 * 8);
      uVar7 = set::at(param_1,uVar13);
      iVar4 = GetDriveLetterFromUniqueId(uVar7,(char *)&local_59);
      uVar7 = uVar13;
      if (iVar4 != 0) {
        uStack_16 = 0x1a3;
        goto LAB_00394a88;
      }
      uVar8 = mpr::msidconv::GetSlotIDFromDriveLetter((msidconv *)puVar2,local_59);
      if (uVar8 == 0xffffffff) {
        uStack_16 = 0x1a4;
      }
      else {
        this_00 = *(headerStructure **)(puVar1 + (ulong)uVar8 * 8);
        uVar7 = uVar13 >> 1;
        uVar9 = set::at(param_1,uVar7);
        iVar4 = GetDriveLetterFromUniqueId(uVar9,(char *)&local_59);
        if (iVar4 != 0) {
          uStack_16 = 0x1a5;
          goto LAB_00394a88;
        }
        uVar9 = mpr::msidconv::GetSlotIDFromDriveLetter((msidconv *)puVar2,local_59);
        if (uVar9 != 0xffffffff) {
          this_01 = *(headerStructure **)(puVar1 + (ulong)uVar9 * 8);
          uVar10 = set::at(param_1,0);
          local_78 = uVar10 & 0x1ffff;
          uVar11 = set::at(param_1,uVar13);
          uVar12 = set::at(param_1,uVar7);
          cVar3 = headerStructure::IsTrueBitmap(this,local_78);
          if (cVar3 == '\0') {
            return 0x407;
          }
          cVar3 = headerStructure::IsTrueBitmap(this_00,uVar11 & 0x1ffff);
          if (cVar3 == '\0') {
            return 0x407;
          }
          cVar3 = headerStructure::IsTrueBitmap(this_01,uVar12 & 0x1ffff);
          if (cVar3 == '\0') {
            return 0x407;
          }
          iVar4 = GetValue<sidb::ForDateViewValue>((ulong)uVar5,param_2,uVar10 & 0x1ffff,local_48);
          if (iVar4 != 0) {
            return iVar4;
          }
          iVar4 = GetValue<sidb::ForDateViewValue>((ulong)uVar8,param_2,uVar11 & 0x1ffff,local_30);
          if (iVar4 != 0) {
            return iVar4;
          }
          iVar4 = GetValue<sidb::ForDateViewValue>
                            (uVar9,param_2,uVar12 & 0x1ffff,(ForDateViewValue *)&local_18);
          puVar2 = PTR_g_msidconv_00402dc8;
          if (iVar4 != 0) {
            return iVar4;
          }
          if (param_2 == 0x5c) {
            local_3c = uVar5;
            local_24 = uVar8;
            local_c = uVar9;
          }
          uVar5 = 0;
LAB_00394d7c:
          do {
            uVar8 = uVar7;
            cVar3 = ForDateViewValue::operator==(param_3,local_48);
            if (cVar3 != '\0') {
LAB_00394d90:
              *param_6 = uVar5;
              return 0;
            }
            cVar3 = ForDateViewValue::operator==(param_3,(ForDateViewValue *)&local_18);
            if (cVar3 != '\0') {
              *param_6 = uVar8;
              return 0;
            }
            cVar3 = ForDateViewValue::operator==(param_3,local_30);
            if (cVar3 != '\0') {
LAB_00394dd0:
              *param_6 = uVar13;
              return 0;
            }
            if (param_4 == '\0') {
              cVar3 = ForDateViewValue::operator<(param_3,local_48);
              if (cVar3 != '\0') goto LAB_00394d90;
              cVar3 = ForDateViewValue::operator<(local_30,param_3);
              if (cVar3 != '\0') goto LAB_00394dd0;
            }
            if (uVar13 == uVar5 + 1) {
              if (param_4 != '\0') {
                return 0x402;
              }
              if (param_5 != '\0') {
                uVar5 = 0xffffffff;
              }
              goto LAB_00394d90;
            }
            cVar3 = ForDateViewValue::operator<(local_48,param_3);
            if ((cVar3 == '\0') ||
               (cVar3 = ForDateViewValue::operator<(param_3,(ForDateViewValue *)&local_18),
               cVar3 == '\0')) goto LAB_00394e58;
            uVar7 = uVar5 + uVar8 >> 1;
            local_24 = local_c;
            local_20 = local_8;
            uVar13 = set::at(param_1,uVar7);
            uVar9 = set::at(param_1,uVar7);
            iVar4 = GetDriveLetterFromUniqueId(uVar9,(char *)&local_59);
            if (iVar4 != 0) {
              local_56 = 0x1a7;
              goto LAB_00395050;
            }
            uVar15 = mpr::msidconv::GetSlotIDFromDriveLetter((msidconv *)puVar2,local_59);
            if ((uint)uVar15 == 0xffffffff) {
              local_56 = 0x1a8;
              goto LAB_00394f1c;
            }
            iVar4 = GetValue<sidb::ForDateViewValue>
                              (uVar15,param_2,uVar13 & 0x1ffff,(ForDateViewValue *)&local_18);
            if (iVar4 != 0) {
              return iVar4;
            }
            uVar13 = uVar8;
            if (param_2 == 0x5c) {
              local_c = (uint)uVar15;
            }
          } while( true );
        }
        uStack_16 = 0x1a6;
      }
    }
    uStack_11 = 0;
    uStack_12 = 0;
    uStack_13 = 0;
    uStack_14 = 2;
    local_18 = 0x2470;
    local_10 = set::at(param_1,uVar7);
    uVar15 = 0x10;
    local_c = (uint)local_59;
  }
  else {
    uStack_16 = 0x1a1;
    uVar7 = 0;
LAB_00394a88:
    uStack_11 = 0;
    uStack_12 = 0;
    uStack_13 = 0;
    uStack_14 = 3;
    local_18 = 0x2470;
    local_10 = set::at(param_1,uVar7);
    uVar15 = 0xc;
  }
  puVar14 = &local_18;
LAB_00394b04:
  FUN_003896c0(puVar14,uVar15);
  return 0x407;
LAB_00394e58:
  cVar3 = ForDateViewValue::operator<((ForDateViewValue *)&local_18,param_3);
  uVar7 = uVar8;
  if ((cVar3 != '\0') && (cVar3 = ForDateViewValue::operator<(param_3,local_30), cVar3 != '\0')) {
    uVar7 = uVar13 + uVar8 >> 1;
    local_3c = local_c;
    local_38 = local_8;
    uVar5 = set::at(param_1,uVar7);
    uVar9 = set::at(param_1,uVar7);
    iVar4 = GetDriveLetterFromUniqueId(uVar9,(char *)&local_59);
    if (iVar4 == 0) {
      uVar15 = mpr::msidconv::GetSlotIDFromDriveLetter((msidconv *)puVar2,local_59);
      if ((uint)uVar15 != 0xffffffff) {
        iVar4 = GetValue<sidb::ForDateViewValue>
                          (uVar15,param_2,uVar5 & 0x1ffff,(ForDateViewValue *)&local_18);
        if (iVar4 != 0) {
          return iVar4;
        }
        uVar5 = uVar8;
        if (param_2 == 0x5c) {
          local_c = (uint)uVar15;
        }
        goto LAB_00394d7c;
      }
      local_56 = 0x1aa;
LAB_00394f1c:
      local_51 = 0;
      local_52 = 0;
      local_53 = 0;
      local_54 = 2;
      local_58 = 0x2470;
      local_50 = set::at(param_1,uVar7);
      uVar15 = 0x10;
      local_4c = (uint)local_59;
    }
    else {
      local_56 = 0x1a9;
LAB_00395050:
      local_51 = 0;
      local_52 = 0;
      local_53 = 0;
      local_54 = 3;
      local_58 = 0x2470;
      local_50 = set::at(param_1,uVar7);
      uVar15 = 0xc;
    }
    puVar14 = &local_58;
    goto LAB_00394b04;
  }
  goto LAB_00394d7c;
}

