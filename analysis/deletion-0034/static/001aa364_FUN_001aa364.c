// FUN_001aa364
// Ghidra VMA: 001aa364; ELF VMA = Ghidra - 0x100000

void FUN_001aa364(ulong *param_1,char *param_2)

{
  char *pcVar1;
  ulong uVar2;
  ulong local_8;
  
  *param_1 = (ulong)(param_1 + 2);
  if (param_2 != (char *)0x0) {
    local_8 = strlen(param_2);
    pcVar1 = param_2 + local_8;
    if (0xf < local_8) {
      uVar2 = std::__cxx11::string::_M_create(param_1,(ulong)&local_8);
      *param_1 = uVar2;
      param_1[2] = local_8;
    }
    std::__cxx11::string::_S_copy_chars((char *)*param_1,param_2,pcVar1);
    param_1[1] = local_8;
    *(undefined1 *)(*param_1 + local_8) = 0;
    return;
  }
                    /* WARNING: Subroutine does not return */
  std::__throw_logic_error("basic_string::_M_construct null not valid");
}

