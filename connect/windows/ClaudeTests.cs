using System;
using System.IO;

// 가짜 claude 실행 파일로 LocalClaude 의 입력 · 출력 문자표를 확인한다 (실제 구독 · 모델 호출 없음).
internal static class ClaudeTests {
    static void Require(bool ok, string name) {
        if (!ok) throw new InvalidDataException(name);
        Console.WriteLine("PASS " + name);
    }
    public static void Main(string[] args) {
        const string text = "기획 42 ℃ · 15 mA ± 5 % · Ω µF\nBOM second line \"인용\"";
        Require(LocalClaude.Run(args[0], text, "", "", 20000) == text, "Korean, units and line breaks survive the round trip");
        try {
            LocalClaude.Run(args[0], "BROKEN", "", "", 20000);
            throw new Exception("unreadable answer was accepted");
        } catch (UnreadableAnswer) { Require(true, "unreadable answer is not reported as empty"); }
        try {
            LocalClaude.Run(args[0], "EMPTY", "", "", 20000);
            throw new Exception("empty answer was accepted");
        } catch (InvalidDataException) { Require(true, "empty answer stays empty"); }
    }
}
