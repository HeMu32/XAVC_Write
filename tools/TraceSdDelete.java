/*
 * Export the observed M4 deletion entry points and their direct callees.
 * Run against the existing read-only libmpr project; no firmware/card writes.
 */
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashSet;
import java.util.Set;

public class TraceSdDelete extends GhidraScript {
    public void run() throws Exception {
        Path root = Path.of(getSourceFile().getAbsolutePath()).getParent().getParent();
        Path out = root.resolve("analysis/deletion-0034/static");
        Files.createDirectories(out);
        long[] seeds = {0x1ac758L, 0x1b0b4cL, 0x1b076cL, 0x391834L,
                        0x391718L, 0x38b7ecL, 0x1ae380L, 0x28223cL, 0x28233cL,
                        0x28e55cL, 0x2875c0L};
        Set<Function> selected = new LinkedHashSet<>();
        Set<Function> initial = new LinkedHashSet<>();
        for (long entry : seeds) {
            Function f = getFunctionAt(toAddr(entry));
            if (f == null) {
                disassemble(toAddr(entry));
                f = createFunction(toAddr(entry), null);
            }
            if (f == null) throw new IllegalStateException("Missing seed " + Long.toHexString(entry));
            initial.add(f);
            selected.add(f);
        }
        for (Function f : initial) {
            for (Function child : f.getCalledFunctions(monitor)) {
                if (!child.isExternal() && !child.isThunk()) selected.add(child);
            }
        }
        DecompInterface dec = new DecompInterface();
        dec.openProgram(currentProgram);
        StringBuilder index = new StringBuilder("ghidra\telf\tname\tcallees\n");
        for (Function f : selected) {
            String base = f.getEntryPoint() + "_" +
                f.getName().replaceAll("[^A-Za-z0-9_.-]", "_");
            DecompileResults result = dec.decompileFunction(f, 60, monitor);
            String header = "// " + f.getName(true) + "\n// Ghidra VMA: " +
                f.getEntryPoint() + "; ELF VMA = Ghidra - 0x100000\n";
            Files.writeString(out.resolve(base + ".c"), header +
                (result.decompileCompleted() ? result.getDecompiledFunction().getC() :
                 "// ERROR: " + result.getErrorMessage()));
            StringBuilder asm = new StringBuilder(header);
            for (Instruction instruction :
                 currentProgram.getListing().getInstructions(f.getBody(), true)) {
                byte[] bytes = instruction.getBytes();
                StringBuilder hex = new StringBuilder();
                for (byte b : bytes) hex.append(String.format("%02x", b & 255));
                asm.append(instruction.getAddress()).append(" ").append(hex)
                   .append(" ").append(instruction).append("\n");
            }
            Files.writeString(out.resolve(base + ".asm"), asm.toString());
            index.append(f.getEntryPoint()).append("\t")
                 .append(Long.toHexString(f.getEntryPoint().getOffset() - 0x100000L))
                 .append("\t").append(f.getName(true)).append("\t");
            for (Function child : f.getCalledFunctions(monitor)) {
                index.append(child.getEntryPoint()).append(":").append(child.getName(true)).append(";");
            }
            index.append("\n");
            println("SD_DELETE_EXPORT " + f.getEntryPoint() + " " + f.getName(true));
        }
        dec.dispose();
        Files.writeString(out.resolve("index.tsv"), index.toString());
        println("SD_DELETE_EXPORT_COUNT " + selected.size());
    }
}
