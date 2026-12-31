import { createUseVariable } from "@styleframe/theme";
import { createVariableFunction } from "styleframe";

export type Variable = ReturnType<ReturnType<typeof createVariableFunction>>;
export type VPPair = [Variable, string];

export const useColorDesignTokens = createUseVariable("color");
