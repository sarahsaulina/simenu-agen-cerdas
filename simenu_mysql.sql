-- ============================================================================
-- SKEMA BASIS DATA MYSQL — SIMENU (Smart Intelligent Menu & Grocery Planner)
-- Kelompok 6 — Kelas F5A5 — Universitas Bhayangkara Jakarta Raya
-- Sesuai Rancangan Tabel 8 (Subbab 5.3) & Lampiran A Tabel 19 Proposal
-- Cara impor manual: Buka phpMyAdmin (XAMPP) -> Import -> pilih file ini -> Go
-- (Atau jalankan server SIMENU dengan DB_ENGINE=mysql agar dibuat otomatis!)
-- ============================================================================

CREATE DATABASE IF NOT EXISTS `simenu_db`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `simenu_db`;

CREATE TABLE IF NOT EXISTS `users` (
  `user_id` VARCHAR(64) NOT NULL,
  `username` VARCHAR(100) NOT NULL,
  `email` VARCHAR(150) DEFAULT NULL,
  `password_hash` VARCHAR(255) DEFAULT '',
  `role` VARCHAR(32) DEFAULT 'Pengguna',
  `is_guest` TINYINT(1) DEFAULT 0,
  `created_at` DOUBLE NOT NULL,
  PRIMARY KEY (`user_id`),
  UNIQUE KEY `uq_users_email` (`email`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `household_profiles` (
  `user_id` VARCHAR(64) NOT NULL,
  `servings` INT DEFAULT 2,
  `weekly_budget` INT DEFAULT 350000,
  `days` INT DEFAULT 7,
  `allergens_json` TEXT NOT NULL,
  `max_cook_time` INT DEFAULT 40,
  `channels` VARCHAR(100) DEFAULT 'Pasar & Minimarket',
  `kitchen_tools_json` TEXT NOT NULL,
  `goal` VARCHAR(150) DEFAULT 'Siapkan makanan untuk seminggu',
  `updated_at` DOUBLE NOT NULL,
  PRIMARY KEY (`user_id`),
  CONSTRAINT `fk_profile_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `sessions` (
  `session_id` VARCHAR(128) NOT NULL,
  `user_id` VARCHAR(64) NOT NULL,
  `created_at` DOUBLE NOT NULL,
  PRIMARY KEY (`session_id`),
  KEY `idx_sessions_user` (`user_id`),
  CONSTRAINT `fk_session_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `messages` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `session_id` VARCHAR(128) NOT NULL,
  `role` VARCHAR(20) NOT NULL,
  `content` TEXT NOT NULL,
  `trace_json` LONGTEXT,
  `timestamp` DOUBLE NOT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_messages_session` (`session_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `recipes` (
  `recipe_id` VARCHAR(32) NOT NULL,
  `title` VARCHAR(150) NOT NULL,
  `slot_cocok_json` TEXT NOT NULL,
  `cook_time` INT NOT NULL,
  `base_servings` INT DEFAULT 2,
  `allergens_json` TEXT NOT NULL,
  `main_protein` VARCHAR(50) NOT NULL,
  `kcal` INT NOT NULL,
  `protein` INT NOT NULL,
  `base_cost` INT NOT NULL,
  `pref` INT DEFAULT 2,
  `ingredients_json` LONGTEXT NOT NULL,
  `steps_json` LONGTEXT NOT NULL,
  `tools_json` TEXT NOT NULL,
  `gambar` LONGTEXT,
  `source` VARCHAR(150) NOT NULL,
  `is_user_recipe` TINYINT(1) DEFAULT 0,
  `owner_id` VARCHAR(64) DEFAULT 'system',
  PRIMARY KEY (`recipe_id`),
  KEY `idx_recipes_owner` (`owner_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `user_favorites` (
  `user_id` VARCHAR(64) NOT NULL,
  `recipe_id` VARCHAR(32) NOT NULL,
  `created_at` DOUBLE NOT NULL,
  PRIMARY KEY (`user_id`, `recipe_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `price_quotes` (
  `ingredient_name` VARCHAR(120) NOT NULL,
  `price` INT NOT NULL,
  `per_qty` DOUBLE NOT NULL,
  `unit` VARCHAR(32) NOT NULL,
  `category` VARCHAR(64) NOT NULL,
  `source` VARCHAR(150) NOT NULL,
  `retrieved_at` VARCHAR(32) NOT NULL,
  `confidence` DOUBLE DEFAULT 0.9,
  PRIMARY KEY (`ingredient_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `meal_plans` (
  `plan_id` VARCHAR(64) NOT NULL,
  `user_id` VARCHAR(64) NOT NULL,
  `week_start` VARCHAR(32) NOT NULL,
  `days` INT NOT NULL,
  `servings` INT NOT NULL,
  `budget` INT NOT NULL,
  `total_cost` INT NOT NULL,
  `avg_kcal` INT NOT NULL,
  `avg_protein` DOUBLE NOT NULL,
  `status` VARCHAR(32) DEFAULT 'valid',
  `verifier_json` LONGTEXT NOT NULL,
  `explanation` TEXT NOT NULL,
  `trace_json` LONGTEXT,
  `schedule_json` LONGTEXT,
  `created_at` DOUBLE NOT NULL,
  PRIMARY KEY (`plan_id`),
  KEY `idx_meal_plans_user` (`user_id`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `planned_meals` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `plan_id` VARCHAR(64) NOT NULL,
  `day_index` INT NOT NULL,
  `day_name` VARCHAR(32) NOT NULL,
  `slot` VARCHAR(32) NOT NULL,
  `recipe_id` VARCHAR(32) NOT NULL,
  `title` VARCHAR(150) NOT NULL,
  `est_cost` INT NOT NULL,
  `kcal` INT NOT NULL,
  `protein` INT NOT NULL,
  `cook_time` INT NOT NULL,
  `main_protein` VARCHAR(50) NOT NULL,
  `swapped` TINYINT(1) DEFAULT 0,
  PRIMARY KEY (`id`),
  KEY `idx_planned_meals_plan` (`plan_id`),
  CONSTRAINT `fk_planned_plan` FOREIGN KEY (`plan_id`) REFERENCES `meal_plans` (`plan_id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `shopping_items` (
  `item_id` INT NOT NULL AUTO_INCREMENT,
  `plan_id` VARCHAR(64) NOT NULL,
  `ingredient_name` VARCHAR(120) NOT NULL,
  `category` VARCHAR(64) NOT NULL,
  `qty_needed` DOUBLE NOT NULL,
  `unit` VARCHAR(32) NOT NULL,
  `est_price` INT DEFAULT NULL,
  `source` VARCHAR(150) NOT NULL,
  `checked` TINYINT(1) DEFAULT 0,
  PRIMARY KEY (`item_id`),
  KEY `idx_shopping_plan` (`plan_id`),
  CONSTRAINT `fk_shopping_plan` FOREIGN KEY (`plan_id`) REFERENCES `meal_plans` (`plan_id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `user_pantry` (
  `user_id` VARCHAR(64) NOT NULL,
  `ingredient_name` VARCHAR(120) NOT NULL,
  `qty` DOUBLE NOT NULL,
  `unit` VARCHAR(32) NOT NULL,
  `status` VARCHAR(32) DEFAULT 'ada',
  `updated_at` DOUBLE NOT NULL,
  PRIMARY KEY (`user_id`, `ingredient_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `audit_logs` (
  `event_id` VARCHAR(64) NOT NULL,
  `actor` VARCHAR(64) DEFAULT 'pengguna_utama',
  `event_type` VARCHAR(80) NOT NULL,
  `metadata_json` LONGTEXT NOT NULL,
  `timestamp` DOUBLE NOT NULL,
  PRIMARY KEY (`event_id`),
  KEY `idx_audit_ts` (`timestamp`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
