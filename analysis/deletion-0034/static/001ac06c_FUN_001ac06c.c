// FUN_001ac06c
// Ghidra VMA: 001ac06c; ELF VMA = Ghidra - 0x100000

string * FUN_001ac06c(string *param_1,string *param_2,long *param_3)

{
  string *psVar1;
  ulong uVar2;
  
  if (*(string **)param_2 == param_2 + 0x10) {
    uVar2 = 0xf;
  }
  else {
    uVar2 = *(ulong *)(param_2 + 0x10);
  }
  if (uVar2 < (ulong)(*(long *)(param_2 + 8) + param_3[1])) {
    uVar2 = 0xf;
    if ((long *)*param_3 != param_3 + 2) {
      uVar2 = param_3[2];
    }
    if ((ulong)(*(long *)(param_2 + 8) + param_3[1]) <= uVar2) {
      psVar1 = (string *)std::__cxx11::string::insert((ulong)param_3,(string *)0x0);
      goto LAB_001ac0d4;
    }
  }
  psVar1 = (string *)std::__cxx11::string::append(param_2);
LAB_001ac0d4:
  std::__cxx11::string::string(param_1,psVar1);
  return param_1;
}

