// expo-router/testing-library replaces Reanimated with its own mock, where every
// animation is already at its end. That mock lacks one hook the theme reads.
require("react-native-reanimated/mock").useReducedMotion = () => false;
