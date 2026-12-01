// mpr::EditMovie
// ELF VMA: 0xb4120; Ghidra VMA: 001b4120

/* mpr::EditMovie(void*) */

void mpr::EditMovie(void *param_1)

{
  pthread_mutex_t *__mutex;
  int iVar1;
  uint uVar2;
  int iVar3;
  uint uVar4;
  undefined4 uVar5;
  bool bVar6;
  undefined *puVar7;
  undefined2 local_638;
  undefined2 local_636;
  undefined1 local_634;
  undefined1 local_633;
  undefined1 local_632;
  undefined1 local_631;
  uint local_630;
  uint uStack_62c;
  int local_628;
  int iStack_624;
  undefined2 local_620;
  undefined2 local_61e;
  undefined1 local_61c;
  undefined1 local_61b;
  undefined1 local_61a;
  undefined1 local_619;
  undefined4 local_618;
  
  local_61c = 3;
  local_61e = 0x900;
  local_618 = SUB84(param_1,0);
  local_61b = 0;
  local_61a = 0;
  local_619 = 0;
  local_620 = 0x21b0;
  FUN_001aa3f8(&local_620,0xc);
  iVar1 = *(int *)((long)param_1 + 0x18);
  iVar3 = *(int *)((long)param_1 + 0x1c);
  uVar2 = *(uint *)((long)param_1 + 0x38);
  uVar4 = *(uint *)((long)param_1 + 0x3c);
  memcpy(&local_620,*(void **)((long)param_1 + 0x30),0x620);
  bVar6 = *(bool *)((long)param_1 + 0x28);
  local_634 = 1;
  uVar5 = *(undefined4 *)((long)param_1 + 0x40);
  local_636 = 0x901;
  local_633 = 0;
  local_632 = 0;
  local_631 = 0;
  local_638 = 0x21b0;
  local_630 = uVar2;
  uStack_62c = uVar4;
  local_628 = iVar1;
  iStack_624 = iVar3;
  FUN_001aa3f8(&local_638,0x18);
  local_633 = 0;
  local_634 = 2;
  local_632 = 0;
  local_636 = 0x902;
  local_631 = 0;
  local_638 = 0x21b0;
  local_630 = (uint)&local_620;
  uStack_62c = (uint)bVar6;
  FUN_001aa3f8(&local_638,0x10);
  if (iVar1 == 0) {
    DAT_0047a474 = DeleteMovie(uVar4,uVar2,iVar3,bVar6,&local_620);
  }
  else if (iVar1 == 1) {
    DAT_0047a474 = ProtectMovie(uVar4,uVar2,iVar3,&local_620,bVar6);
  }
  else if (iVar1 == 2) {
    DAT_0047a474 = RotateMovie(uVar4,uVar2,iVar3,(recordInfo *)&local_620);
  }
  else if (iVar1 == 5) {
    DAT_0047a474 = ClipStatusMovie(uVar4,uVar2,iVar3,&local_620,bVar6,uVar5);
  }
  else {
    DAT_0047a474 = RatingMovie(uVar4,uVar2,iVar3,(recordInfo *)&local_620,bVar6);
  }
  puVar7 = PTR_s_editQueueLock_00401bf0;
  __mutex = (pthread_mutex_t *)(PTR_s_editQueueLock_00401bf0 + 8);
  pthread_mutex_lock(__mutex);
  pthread_cond_signal((pthread_cond_t *)(puVar7 + 0x38));
  pthread_mutex_unlock(__mutex);
  local_633 = 0;
  local_632 = 0;
  local_634 = 3;
  local_631 = 0;
  local_638 = 0x21b0;
  local_636 = 0x9ff;
  local_630 = DAT_0047a474;
  FUN_001aa3f8(&local_638,0xc);
  return;
}

