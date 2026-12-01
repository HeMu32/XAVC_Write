// sidb::GetValue<sidb::ForDateViewValue>
// ELF VMA: 0x294924; Ghidra VMA: 00394924

/* int sidb::GetValue<sidb::ForDateViewValue>(unsigned int, sidb::COL_ID, unsigned int,
   sidb::ForDateViewValue*) */

int sidb::GetValue<sidb::ForDateViewValue>(uint param_1,int param_2,uint param_3,ulong *param_4)

{
  ushort uVar1;
  char cVar2;
  int iVar3;
  ulong uVar4;
  headerStructure *this;
  
  if (param_4 != (ulong *)0x0 && param_1 != 0xffffffff) {
    this = *(headerStructure **)(PTR_gp_db_004017c8 + (ulong)param_1 * 8);
    cVar2 = headerStructure::IsTrueBitmap(this,param_3);
    iVar3 = 0x403;
    if (((cVar2 != '\0') && (param_2 < 0x5d)) && (param_2 == 0x5c)) {
      uVar4 = (ulong)(param_3 * *(int *)(this + 0x30));
      uVar1 = *(ushort *)(this + uVar4 + 0x1000e);
      *param_4 = (ulong)*(uint *)(this + uVar4 + 0x10014) |
                 ((ulong)(*(uint *)(this + uVar4 + 0x10010) >> 0xc) & 0xfff) << 0x20;
      *(uint *)(param_4 + 1) = (byte)this[uVar4 + 0x10007] & 0xf;
      *(undefined4 *)((long)param_4 + 0xc) = 0xffffffff;
      iVar3 = 0;
      *(uint *)(param_4 + 2) =
           ((byte)this[uVar4 + 0x1000e] & 3) * 0x4000 + (uint)(uVar1 >> 2) |
           (uint)(*(ushort *)(this + uVar4 + 0x1000c) >> 6) << 0x10;
    }
    return iVar3;
  }
  return 0x403;
}

