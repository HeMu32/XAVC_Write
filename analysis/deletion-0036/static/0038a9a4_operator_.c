// sidb::ForDateViewValue::operator<
// ELF VMA: 0x28a9a4; Ghidra VMA: 0038a9a4

/* sidb::ForDateViewValue::TEMPNAMEPLACEHOLDERVALUE(sidb::ForDateViewValue const&) const */

bool __thiscall sidb::ForDateViewValue::operator<(ForDateViewValue *this,ForDateViewValue *param_1)

{
  int iVar1;
  bool bVar2;
  bool bVar3;
  
  if (*(ulong *)this < *(ulong *)param_1) {
    return true;
  }
  bVar2 = false;
  if (*(ulong *)param_1 < *(ulong *)this) {
    return false;
  }
  iVar1 = *(int *)(this + 8);
  if (iVar1 - 2U < 2) {
    if (*(int *)(param_1 + 8) == 1) {
      return true;
    }
    if (iVar1 != 3) goto LAB_0038aa40;
    bVar3 = *(int *)(param_1 + 8) == 2;
  }
  else {
    if (iVar1 == 1) {
      if (*(int *)(param_1 + 8) - 2U < 2) {
        return false;
      }
      goto LAB_0038aa10;
    }
LAB_0038aa40:
    if (iVar1 != 2) goto LAB_0038aa10;
    bVar2 = true;
    bVar3 = *(int *)(param_1 + 8) == 3;
  }
  if (bVar3) {
    return bVar2;
  }
LAB_0038aa10:
  bVar2 = true;
  if ((*(uint *)(param_1 + 0xc) <= *(uint *)(this + 0xc)) &&
     (bVar2 = false, *(uint *)(this + 0xc) <= *(uint *)(param_1 + 0xc))) {
    bVar2 = *(uint *)(this + 0x10) < *(uint *)(param_1 + 0x10);
  }
  return bVar2;
}

